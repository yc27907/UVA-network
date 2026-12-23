#ifndef SECUREAODV_EDGE_PROBE_APP_H
#define SECUREAODV_EDGE_PROBE_APP_H

#include <map>
#include <string>
#include <omnetpp.h>

#include "inet/applications/base/ApplicationBase.h"
#include "inet/networklayer/common/L3Address.h"
#include "inet/transportlayer/contract/udp/UdpSocket.h"
#include "SecureAodvPackets_m.h"

namespace secureaodv {

class AodvSecurityGuard;

struct PendingVerify {
    inet::L3Address candidateAddr;
    uint32_t claimedSeq = 0;
    omnetpp::simtime_t sentAt = 0;
};

class EdgeProbeApp : public inet::ApplicationBase, public inet::UdpSocket::ICallback
{
  protected:
    inet::UdpSocket socket;
    inet::UdpSocket spoofSocket;
    AodvSecurityGuard *secGuard = nullptr;

    std::string role = "none";
    int localPort = 9001;
    int destPort = 9001;
    inet::L3Address destAddr;
    std::string pairwiseKey;
    bool defenseEnabled = true;

    omnetpp::simtime_t probeStartTime = 4.0;
    omnetpp::simtime_t probeInterval = 1.0;
    omnetpp::simtime_t probeTimeout = 0.8;
    int maxConsecutiveTimeouts = 2;

    omnetpp::simtime_t spoofStartTime = 12.0;
    omnetpp::simtime_t spoofInterval = 2.0;
    int spoofCount = 8;
    int spoofSent = 0;
    inet::L3Address spoofTargetOrigin;
    inet::L3Address spoofClaimedDest;

    omnetpp::cMessage *probeTimer = nullptr;
    omnetpp::cMessage *probeTimeoutTimer = nullptr;
    omnetpp::cMessage *spoofTimer = nullptr;

    uint32_t nextProbeSeq = 1;
    uint32_t inflightProbeSeq = 0;
    bool awaitingProbeAck = false;
    int consecutiveTimeouts = 0;
    int totalTimeouts = 0;
    int acknowledged = 0;
    int switches = 0;
    void refreshDisplay() const override;

    // Edge station (N5) own tracked live AODV sequence number
    uint32_t edgeLocalSeq = 1;

    // Origin (N0) pending N5 verification requests keyed by nonce
    uint32_t nextVerifyNonce = 1000;
    std::map<uint32_t, PendingVerify> pendingVerifies;

    omnetpp::simsignal_t probeSentSignal;
    omnetpp::simsignal_t probeAckedSignal;
    omnetpp::simsignal_t probeRttSignal;
    omnetpp::simsignal_t probeTimeoutSignal;
    omnetpp::simsignal_t routeSwitchSignal;
    omnetpp::simsignal_t verifyDisprovedSignal;
    omnetpp::simsignal_t activeNextHopIdSignal;

  protected:
    virtual int numInitStages() const override { return inet::NUM_INIT_STAGES; }
    virtual void initialize(int stage) override;
    virtual void handleMessageWhenUp(omnetpp::cMessage *msg) override;
    virtual void finish() override;

    virtual void handleStartOperation(inet::LifecycleOperation *operation) override;
    virtual void handleStopOperation(inet::LifecycleOperation *operation) override;
    virtual void handleCrashOperation(inet::LifecycleOperation *operation) override;

    virtual void socketDataArrived(inet::UdpSocket *socket, inet::Packet *packet) override;
    virtual void socketErrorArrived(inet::UdpSocket *socket, inet::Indication *indication) override {}
    virtual void socketClosed(inet::UdpSocket *socket) override {}

    uint64_t computeEdgeMac(const inet::Ptr<const EdgeSecPacket> &pkt) const;
    long extractLastOctet(const inet::L3Address &addr) const;
    void emitActiveNextHop();
    void sendProbe();
    void handleProbeTimeout();
    void sendSpoofedRrep();

  public:
    EdgeProbeApp() = default;
    virtual ~EdgeProbeApp();

    bool isOriginRole() const { return role == "origin"; }
    bool isEdgeRole() const { return role == "edge"; }
    void updateEdgeLocalSeq(uint32_t seq);
    void requestSeqVerification(const inet::L3Address &candidateAddr, uint32_t claimedSeq);
};

}  // namespace secureaodv

#endif  // SECUREAODV_EDGE_PROBE_APP_H
