#!/usr/bin/env python3
"""
ToR topology: 1 ToR switch (s1), 1 agg switch (s2),
4 uplinks between them, 8 hosts all on s1.
Uplinks are the bottleneck at 5 Mbps; host links are 50 Mbps.
"""
from mininet.topo import Topo
from mininet.net import Mininet
from mininet.node import OVSSwitch, Controller
from mininet.link import TCLink
from mininet.log import setLogLevel
import subprocess

UPLINK_BW  = 5    # Mbps - bottleneck
HOST_BW    = 50   # Mbps - fast host links force congestion at uplinks

class ToRTopo(Topo):
    def build(self):
        s1 = self.addSwitch('s1', cls=OVSSwitch)
        s2 = self.addSwitch('s2', cls=OVSSwitch)
        # 4 equal-cost uplinks
        for _ in range(4):
            self.addLink(s1, s2, cls=TCLink,
                         bw=UPLINK_BW, delay='1ms',
                         max_queue_size=50, r2q=1)
        # 8 hosts all on s1
        for i in range(1, 9):
            h = self.addHost(f'h{i}', ip=f'10.0.0.{i}/24')
            self.addLink(h, s1, cls=TCLink,
                         bw=HOST_BW, delay='0.1ms', r2q=1)

def build_network():
    topo = ToRTopo()
    net  = Mininet(topo=topo, switch=OVSSwitch,
                   controller=Controller, link=TCLink, autoSetMacs=True)
    net.start()

    # Enable ECN on all hosts
    for h in net.hosts:
        h.cmd('sysctl -w net.ipv4.tcp_ecn=1 > /dev/null')
        h.cmd('sysctl -w net.ipv4.tcp_ecn_fallback=0 > /dev/null')

    # ECN/RED on uplink interfaces (s1-eth1..4 face s2)
    for i in range(1, 5):
        intf = f's1-eth{i}'
        subprocess.run([
            'tc','qdisc','replace','dev',intf,'root','red',
            'limit','100000','min','10000','max','30000',
            'avpkt','1000','burst','20','probability','0.3','ecn'
        ], capture_output=True)

    # ECMP hashing on both switches
    for sw in ['s1','s2']:
        subprocess.run([
            'ovs-vsctl','set','bridge',sw,
            'other-config:multipath-hash-fields=symmetric-l4'
        ], capture_output=True)

    print('[*] Network ready. Testing connectivity...')
    net.pingAll()
    return net

if __name__ == '__main__':
    setLogLevel('info')
    net = build_network()
    net.stop()
