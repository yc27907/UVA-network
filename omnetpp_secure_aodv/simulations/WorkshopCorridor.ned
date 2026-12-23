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
        @display("bgb=1050,480,#F5F9FD");
        @figure[primary](type=polyline; points=216,228,425,125,730,125,939,228; zIndex=-1; lineWidth=5; lineColor=#CBD6E2);
        @figure[backup](type=polyline; points=216,252,425,355,730,355,939,252; zIndex=-1; lineWidth=5; lineColor=#CBD6E2);
        @figure[upper](type=text; pos=579,66; anchor=c; text="PRIMARY   /   N1 + N2"; font=Arial,14,bold; color=#214B82);
        @figure[lower](type=text; pos=579,426; anchor=c; text="BACKUP   /   N3 + N4"; font=Arial,14,bold; color=#00796B);
        @figure[state](type=text; pos=579,216; anchor=c; text="AODV"; font=Arial,18,bold; color=#17345B);
        @figure[stats](type=text; pos=579,258; anchor=c; text=""; font=Arial,13; color=#374E68);
    submodules:
        visualizer: IntegratedCanvasVisualizer {
            @display("p=65,92");
        }
        configurator: Ipv4NetworkConfigurator {
            @display("p=65,211");
        }
        radioMedium: Ieee80211ScalarRadioMedium {
            @display("p=65,335");
        }
        n0: SecureManetRouter {
            @display("p=190,240;i=misc/drone");
        }
        n1: SecureManetRouter {
            @display("p=425,125;i=misc/drone");
        }
        n2: SecureManetRouter {
            @display("p=730,125;i=misc/drone");
        }
        n3: SecureManetRouter {
            @display("p=425,355;i=misc/drone");
        }
        n4: SecureManetRouter {
            @display("p=730,355;i=misc/drone");
        }
        n5: SecureManetRouter {
            @display("p=965,240;i=device/server");
        }
        n6: SecureManetRouter if enableExternalSpoofer {
            @display("p=230,65;i=device/laptop");
        }
}
