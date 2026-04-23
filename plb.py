#!/usr/bin/env python3
"""
PLB (Protective Load Balancing) implementation.
Tracks ECN-marked packets per RTT and triggers rerouting
when congestion thresholds are exceeded.
"""

class PLBFlow:
    def __init__(self, flow_id):
        self.flow_id = flow_id
        self.consecutive_congested = 0
        self.flow_label = flow_id  # used to influence ECMP path
        self.repath_count = 0

        # PLB parameters (from paper)
        self.K = 0.5   # ECN fraction threshold
        self.M = 3     # consecutive congested rounds to trigger repath
        self.N = 12    # max rounds before forced repath

    def on_rtt_end(self, ecn_marked, total_packets):
        """Call this at the end of each RTT with ECN stats."""
        if total_packets == 0:
            return False

        ecn_fraction = ecn_marked / total_packets

        if ecn_fraction > self.K:
            self.consecutive_congested += 1
        else:
            self.consecutive_congested = 0

        if (self.consecutive_congested >= self.M or
                self.consecutive_congested >= self.N):
            self._repath()
            return True

        return False

    def _repath(self):
        """Change flow label to trigger ECMP re-hashing."""
        self.flow_label = (self.flow_label + 1) % 65536
        self.consecutive_congested = 0
        self.repath_count += 1
        print(f"[PLB] Flow {self.flow_id} repathed "
              f"(count={self.repath_count}, "
              f"new_label={self.flow_label})")

    def get_flow_label(self):
        return self.flow_label


class PLBController:
    def __init__(self):
        self.flows = {}

    def get_or_create_flow(self, flow_id):
        if flow_id not in self.flows:
            self.flows[flow_id] = PLBFlow(flow_id)
        return self.flows[flow_id]

    def report_rtt(self, flow_id, ecn_marked, total_packets):
        flow = self.get_or_create_flow(flow_id)
        repathed = flow.on_rtt_end(ecn_marked, total_packets)
        return flow.get_flow_label(), repathed

    def get_stats(self):
        for fid, flow in self.flows.items():
            print(f"Flow {fid}: repathed={flow.repath_count} times, "
                  f"label={flow.flow_label}")


if __name__ == "__main__":
    controller = PLBController()

    print("=== Simulating congested flow ===")
    for rtt in range(10):
        label, repathed = controller.report_rtt(
            flow_id=1,
            ecn_marked=6,
            total_packets=10
        )
        print(f"RTT {rtt+1}: label={label}, repathed={repathed}")

    print("\n=== Simulating uncongested flow ===")
    for rtt in range(5):
        label, repathed = controller.report_rtt(
            flow_id=2,
            ecn_marked=2,
            total_packets=10
        )
        print(f"RTT {rtt+1}: label={label}, repathed={repathed}")

    print("\n=== Stats ===")
    controller.get_stats()
