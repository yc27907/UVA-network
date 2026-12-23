package secureaodv.src;

import inet.applications.contract.IApp;

// UDP 9001 application supporting:
//  - role="origin"       (N0): 1 Hz authenticated probe to N5 + 2-timeout switch + N5 seq verification
//  - role="edge"         (N5): replies to authenticated probes and sequence verification requests
//  - role="spoofer"      (N6): injects wrong-key forged RREP to N0 (Case 1)
//  - role="seq_attacker" (N3): compromised internal relay sending valid-HMAC inflated-seq RREP (Case 2a)
//  - role="none"         (N1..N4): idle relay
simple EdgeProbeApp like IApp
{
    parameters:
        @class(secureaodv::EdgeProbeApp);
        string role = default("none");
        int localPort = default(9001);
        int destPort = default(9001);
        string destAddr = default("10.0.0.6");
        string securityGuardModule = default("^.secGuard");
        string pairwiseKey = default("n0-n5-pairwise-key-2026");
        bool defenseEnabled = default(true);

        // 1 Hz probe parameters (aligned with spec: 2 timeouts ~= 2 s < 5 s flight latch)
        double probeStartTime @unit(s) = default(4s);
        double probeStopTime @unit(s) = default(-1s);
        double probeInterval @unit(s) = default(1s);
        double probeTimeout @unit(s) = default(0.8s);
        int maxConsecutiveTimeouts = default(2);

        // Spoofer / seq_attacker parameters (Case 1 on N6, Case 2a on N3)
        double spoofStartTime @unit(s) = default(12s);
        double spoofInterval @unit(s) = default(2s);
        int spoofCount = default(8);
        string spoofTargetOrigin = default("10.0.0.1");
        string spoofClaimedDest = default("10.0.0.6");

        @display("i=block/app");
        @signal[probeSent](type=long);
        @signal[probeAcked](type=long);
        @signal[probeRtt](type=double);
        @signal[probeTimeoutCount](type=long);
        @signal[routeSwitchTriggered](type=long);
        @signal[verifyDisproved](type=long);
        @signal[activeNextHopId](type=long);
        @statistic[probeSent](record=count,sum);
        @statistic[probeAcked](record=count,sum,vector);
        @statistic[probeRtt](record=vector,mean);
        @statistic[probeTimeoutCount](record=count,sum);
        @statistic[routeSwitchTriggered](record=count,vector);
        @statistic[verifyDisproved](record=count,sum);
        @statistic[activeNextHopId](record=vector);
    gates:
        input socketIn;
        output socketOut;
}
