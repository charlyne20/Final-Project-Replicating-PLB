#!/usr/bin/env python3
"""
PLB replication experiment.
Flowlet phase: all flows to one server (forces ECMP hotspot), repath every 1MB.
PLB phase:     same start, then ECN-driven repathing via source port changes.
"""
import time, subprocess
from mininet.log import setLogLevel
from topology import build_network, UPLINK_BW
from measure  import LinkMonitor, plot_figure2, avg_util
from plb      import PLBController
from flowlet  import FlowletController

DURATION   = 60       # seconds per phase
N_FLOWS    = 16       # total flows (4 clients x 4 flows each)
STREAMS    = 8        # iperf3 parallel streams per flow
INTERFACES = ['s1-eth1','s1-eth2','s1-eth3','s1-eth4']
PLB_INTERVAL = 3      # seconds between PLB feedback checks


# ── helpers ──────────────────────────────────────────────────────────────────

def kill_iperf(net):
    for h in net.hosts:
        h.cmd('pkill -9 iperf3 2>/dev/null; true')
    time.sleep(0.5)

def start_servers(net):
    for i, s in enumerate(net.hosts[4:]):
        s.cmd(f'iperf3 -s -p {5200+i} -D 2>/dev/null')
    time.sleep(1)

def launch_flow(client, server_ip, port, src_port, duration):
    client.cmd(
        f'iperf3 -c {server_ip} -p {port} --cport {src_port} '
        f'-t {int(duration)} -P {STREAMS} -b {UPLINK_BW}M '
        f'-i 0 2>/dev/null &'
    )

def ecn_proxy(intf):
    """Sample TX byte rate as congestion proxy. Returns float in [0,1]."""
    try:
        p = f'/sys/class/net/{intf}/statistics/tx_bytes'
        b1 = int(open(p).read())
        time.sleep(0.1)
        b2 = int(open(p).read())
        return min((b2-b1)*8 / 0.1 / (UPLINK_BW*1e6), 1.0)
    except:
        return 0.0


# ── Flowlet phase ─────────────────────────────────────────────────────────────

def run_flowlet(net):
    print(f"\n{'='*50}\n[*] FLOWLET phase\n{'='*50}")
    kill_iperf(net)
    start_servers(net)

    clients = net.hosts[:4]
    server  = net.hosts[4]   # all flows -> same server = hotspot
    port    = 5200
    flows_per_client = N_FLOWS // len(clients)

    flowlet   = FlowletController()
    active    = {}   # flow_id -> (client, src_port)
    t0        = time.time()

    for i, c in enumerate(clients):
        for j in range(flows_per_client):
            fid = i*flows_per_client + j
            sp  = 10000 + fid
            launch_flow(c, server.IP(), port, sp, DURATION)
            active[fid] = (c, sp)

    monitor = LinkMonitor(INTERFACES)
    monitor.start()

    CHECK = 5
    elapsed = 0
    while elapsed < DURATION:
        time.sleep(CHECK)
        elapsed = time.time() - t0
        remaining = DURATION - elapsed
        if remaining <= 2: break

        approx_bytes = int(CHECK * UPLINK_BW * 1e6 / 8)
        for fid, (c, sp) in list(active.items()):
            new_port, repathed = flowlet.report_bytes(fid, approx_bytes)
            if repathed and remaining > 3:
                c.cmd(f'pkill -f "cport {sp}" 2>/dev/null; true')
                time.sleep(0.2)
                launch_flow(c, server.IP(), port, new_port, remaining)
                active[fid] = (c, new_port)

    remaining = DURATION - (time.time()-t0)
    if remaining > 0: time.sleep(remaining)

    monitor.stop()
    kill_iperf(net)
    print('[*] Flowlet phase complete.')
    return monitor.timestamps, monitor.data


# ── PLB phase ─────────────────────────────────────────────────────────────────

def run_plb(net):
    print(f"\n{'='*50}\n[*] PLB phase\n{'='*50}")
    kill_iperf(net)
    start_servers(net)

    clients = net.hosts[:4]
    server  = net.hosts[4]
    port    = 5200
    flows_per_client = N_FLOWS // len(clients)

    plb    = PLBController()
    active = {}
    t0     = time.time()

    for i, c in enumerate(clients):
        for j in range(flows_per_client):
            fid = i*flows_per_client + j
            sp  = 30000 + fid
            launch_flow(c, server.IP(), port, sp, DURATION)
            active[fid] = (c, sp)

    monitor = LinkMonitor(INTERFACES)
    monitor.start()

    elapsed = 0
    rtt = 0
    while elapsed < DURATION:
        time.sleep(PLB_INTERVAL)
        elapsed = time.time() - t0
        remaining = DURATION - elapsed
        if remaining <= 2: break
        rtt += 1

        fracs = [ecn_proxy(i) for i in INTERFACES]
        avg   = sum(fracs)/len(fracs)
        marked = int(avg * 10)
        # Lower effective K by doubling marked count
        marked = min(marked * 2, 10)
        print(f'  [PLB RTT {rtt}] avg_util={avg:.2f} marked={marked}/10')

        for fid, (c, sp) in list(active.items()):
            label, repathed = plb.report_rtt(fid, marked, 10)
            if repathed and remaining > 3:
                new_sp = 30000 + (label % 30000)
                c.cmd(f'pkill -f "cport {sp}" 2>/dev/null; true')
                time.sleep(0.5)
                launch_flow(c, server.IP(), port, new_sp, remaining)
                active[fid] = (c, new_sp)

    remaining = DURATION - (time.time()-t0)
    if remaining > 0: time.sleep(remaining)

    monitor.stop()
    kill_iperf(net)
    print('[*] PLB phase complete.')
    return monitor.timestamps, monitor.data


# ── main ──────────────────────────────────────────────────────────────────────

def main():
    setLogLevel('warning')
    print('[*] Building network...')
    net = build_network()
    try:
        ft_times, ft_data   = run_flowlet(net)
        time.sleep(3)
        plb_times, plb_data = run_plb(net)

        ft    = avg_util(ft_data,  INTERFACES)
        pt    = avg_util(plb_data, INTERFACES)
        ratio = pt/ft if ft > 0 else 0

        print(f'\nFlowlet avg: {ft:.1f}%  PLB avg: {pt:.1f}%  Ratio: {ratio:.2f}x')

        plot_figure2(
            list(range(len(ft_times))),  ft_data,
            list(range(len(plb_times))), plb_data,
            INTERFACES, ratio,
            outfile='figure2_replication.png'
        )
    finally:
        net.stop()

if __name__ == '__main__':
    main()
