package secureaodv.simulations;

import inet.networklayer.configurator.ipv4.Ipv4NetworkConfigurator;
import inet.physicallayer.wireless.ieee80211.packetlevel.Ieee80211ScalarRadioMedium;
import inet.visualizer.canvas.integrated.IntegratedCanvasVisualizer;
import secureaodv.src.SecureManetRouter;

// 6+1 dual-corridor workshop topology aligned with Exp 1 single-hop range R = 786 m:
//   Primary corridor: N0 -> N1 -> N2 -> N5
//   Backup  corridor: N0 -> N3 -> N4 -> N5
//   Optional external spoofer (Case 1): N6
network WorkshopCorridor
{
    parameters:
        bool enableExternalSpoofer = default(false);
        @display("bgb=1500,960");
    submodules:
        visualizer: IntegratedCanvasVisualizer {
            @display("p=80,80");
        }
        configurator: Ipv4NetworkConfigurator {
            @display("p=80,160");
        }
        radioMedium: Ieee80211ScalarRadioMedium {
            @display("p=80,240");
        }
        n0: SecureManetRouter {
            @display("p=120,480;i=device/drone");
        }
        n1: SecureManetRouter {
            @display("p=520,200;i=device/drone");
        }
        n2: SecureManetRouter {
            @display("p=960,200;i=device/drone");
        }
        n3: SecureManetRouter {
            @display("p=540,760;i=device/drone");
        }
        n4: SecureManetRouter {
            @display("p=960,760;i=device/drone");
        }
        n5: SecureManetRouter {
            @display("p=1380,480;i=device/server");
        }
        n6: SecureManetRouter if enableExternalSpoofer {
            @display("p=320,320;i=device/laptop");
        }
}
