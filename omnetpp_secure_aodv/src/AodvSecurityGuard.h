#ifndef SECUREAODV_AODV_SECURITY_GUARD_H
#define SECUREAODV_AODV_SECURITY_GUARD_H

#include <map>
#include <string>
#include <omnetpp.h>

#include "inet/networklayer/contract/INetfilter.h"
#include "inet/networklayer/contract/IRoutingTable.h"
#include "inet/networklayer/common/L3Address.h"
#include "inet/routing/aodv/AodvControlPackets_m.h"
#include "SecureAodvPackets_m.h"

namespace secureaodv {

class EdgeProbeApp;

class AodvSecurityGuard : public omnetpp::cSimpleModule, public inet::NetfilterBase::HookBase
{
  protected:
    inet::INetfilter *networkProtocol = nullptr;
    inet::IRoutingTable *routingTable = nullptr;
    EdgeProbeApp *edgeProbeApp = nullptr;

    inet::L3Address edgeDestAddr;
    bool defenseEnabled = true;
    std::string groupKey;
    int seqJumpThreshold = 15;
    omnetpp::simtime_t blockDuration = 30.0;
    omnetpp::simtime_t rreqIgnoreUntil = 0.0;

    bool blackholeActive = false;
    omnetpp::simtime_t blackholeStartTime = 12.0;
    int blackholeSeqBoost = 80;
    bool spoofInvalidKey = false;

    // Trusted N5 sequence number tracked at N0
    bool hasTrustedEdgeSeq = false;
    uint32_t lastTrustedEdgeSeq = 0;

    // Next-hop temporary blocklist: nextHopIp -> expiry simtime
    std::map<inet::L3Address, omnetpp::simtime_t> blockedNextHops;

    omnetpp::simsignal_t rrepHmacPassedSignal;
    omnetpp::simsignal_t rrepHmacDroppedSignal;
    omnetpp::simsignal_t rrepBlockedHopDroppedSignal;
    omnetpp::simsignal_t blackholeSeqFlaggedSignal;
    omnetpp::simsignal_t nextHopBlockedSignal;
    omnetpp::simsignal_t blackholeDataDroppedSignal;

  protected:
    virtual int numInitStages() const override { return inet::NUM_INIT_STAGES; }
    virtual void initialize(int stage) override;
    virtual void finish() override;

    uint64_t computeRrepHmac(const inet::Ptr<const inet::aodv::Rrep> &rrep,
                             const std::string &keyStr) const;
    bool isBlocked(const inet::L3Address &addr) const;
    void purgeExpiredBlocks();
    bool hasActiveRouteTo(const inet::L3Address &dest) const;

  public:
    ~AodvSecurityGuard() override = default;

    // Public control & telemetry APIs called by EdgeProbeApp
    void blockNextHop(const inet::L3Address &nextHop, const char *reason);
    bool blockCurrentNextHopTo(const inet::L3Address &dest, const char *reason);
    inet::L3Address getCurrentNextHopTo(const inet::L3Address &dest) const;
    void updateTrustedEdgeSeq(uint32_t seqNum);
    uint32_t getLastTrustedEdgeSeq() const { return lastTrustedEdgeSeq; }

    // INetfilter::IHook overrides
    virtual Result datagramPreRoutingHook(inet::Packet *datagram) override;
    virtual Result datagramForwardHook(inet::Packet *datagram) override;
    virtual Result datagramPostRoutingHook(inet::Packet *datagram) override { return ACCEPT; }
    virtual Result datagramLocalInHook(inet::Packet *datagram) override { return ACCEPT; }
    virtual Result datagramLocalOutHook(inet::Packet *datagram) override;
};

}  // namespace secureaodv

#endif  // SECUREAODV_AODV_SECURITY_GUARD_H
