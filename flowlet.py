#!/usr/bin/env python3
"""
Flowlet switching baseline.
Reroutes flows every 1MB regardless of congestion.
"""

import threading


class FlowletFlow:
    def __init__(self, flow_id):
        self.flow_id = flow_id
        self.bytes_sent = 0
        self.src_port = 10000 + flow_id
        self.repath_count = 0
        self.lock = threading.Lock()

        # Flowlet threshold: repath every 1MB
        self.THRESHOLD = 1_000_000  # 1MB in bytes

    def on_bytes_sent(self, num_bytes):
        """Call whenever bytes are sent. Returns new src_port if repathed."""
        with self.lock:
            self.bytes_sent += num_bytes

            if self.bytes_sent >= self.THRESHOLD:
                self.bytes_sent = 0
                self._repath()
                return self.src_port

        return None

    def _repath(self):
        """Change source port to trigger ECMP re-hashing."""
        self.src_port = (self.src_port % 55000) + 10001
        self.repath_count += 1
        print(f"[Flowlet] Flow {self.flow_id} repathed at 1MB "
              f"(count={self.repath_count}, "
              f"new_port={self.src_port})")

    def get_src_port(self):
        return self.src_port


class FlowletController:
    def __init__(self):
        self.flows = {}

    def get_or_create_flow(self, flow_id):
        if flow_id not in self.flows:
            self.flows[flow_id] = FlowletFlow(flow_id)
        return self.flows[flow_id]

    def report_bytes(self, flow_id, num_bytes):
        flow = self.get_or_create_flow(flow_id)
        new_port = flow.on_bytes_sent(num_bytes)
        return flow.get_src_port(), new_port is not None

    def get_stats(self):
        for fid, flow in self.flows.items():
            print(f"Flow {fid}: repathed={flow.repath_count} times, "
                  f"port={flow.src_port}")


if __name__ == "__main__":
    controller = FlowletController()

    print("=== Simulating flowlet switching ===")
    for chunk in range(30):
        port, repathed = controller.report_bytes(
            flow_id=1,
            num_bytes=100_000  # 100KB per chunk
        )
        if repathed:
            print(f"  Chunk {chunk+1}: REPATHED -> port={port}")
        else:
            print(f"  Chunk {chunk+1}: continuing on port={port}")

    print("\n=== Stats ===")
    controller.get_stats()
