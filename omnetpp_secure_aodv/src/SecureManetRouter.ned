package secureaodv.src;

import inet.node.inet.ManetRouter;

// Extends INET 4.5.4 ManetRouter (stock AODV on routingApp) with AodvSecurityGuard + EdgeProbeApp
module SecureManetRouter extends ManetRouter
{
    parameters:
        routingApp.typename = default("inet.routing.aodv.Aodv");
        @display("i=device/drone");
    submodules:
        secGuard: AodvSecurityGuard {
            @display("p=900,320");
        }
        edgeProbe: EdgeProbeApp {
            @display("p=900,140");
        }
    connections allowunconnected:
        edgeProbe.socketOut --> at.in++;
        edgeProbe.socketIn <-- at.out++;
}
