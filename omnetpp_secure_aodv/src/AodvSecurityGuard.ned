package secureaodv.src;

// Non-invasive IPv4 Netfilter security hook paired with stock inet.routing.aodv.Aodv
simple AodvSecurityGuard
{
    parameters:
        @class(secureaodv::AodvSecurityGuard);
        string networkProtocolModule = default("^.ipv4.ip");
        string routingTableModule = default("^.ipv4.routingTable");
        string edgeProbeAppModule = default("^.edgeProbe");
        string edgeDestAddr = default("10.0.0.6");
        bool defenseEnabled = default(true);
        string groupKey = default("workshop-group-key-2026");
        int seqJumpThreshold = default(15);
        double blockDuration @unit(s) = default(30s);
        double rreqIgnoreUntil @unit(s) = default(0s);

        // Fault / attack injection switches (for reproducible baseline vs attack runs)
        bool blackholeActive = default(false);
        double blackholeStartTime @unit(s) = default(12s);
        int blackholeSeqBoost = default(80);
        bool spoofInvalidKey = default(false);

        @display("i=block/shield");
        @signal[rrepHmacPassed](type=long);
        @signal[rrepHmacDropped](type=long);
        @signal[rrepBlockedHopDropped](type=long);
        @signal[blackholeSeqFlagged](type=long);
        @signal[nextHopBlocked](type=long);
        @signal[blackholeDataDropped](type=long);
        @statistic[rrepHmacPassed](record=count,sum);
        @statistic[rrepHmacDropped](record=count,sum);
        @statistic[rrepBlockedHopDropped](record=count,sum);
        @statistic[blackholeSeqFlagged](record=count,sum);
        @statistic[nextHopBlocked](record=count,sum);
        @statistic[blackholeDataDropped](record=count,sum);
}
