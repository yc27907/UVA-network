#include "AodvSecurityGuard.h"
#include "EdgeProbeApp.h"
#include "SimpleHmacSha256.h"

#include <sstream>

#include "inet/common/ModuleAccess.h"
#include "inet/common/Protocol.h"
#include "inet/common/packet/Packet.h"
#include "inet/networklayer/common/L3AddressResolver.h"
#include "inet/networklayer/ipv4/Ipv4Header_m.h"
#include "inet/transportlayer/common/CrcMode_m.h"
#include "inet/transportlayer/udp/UdpHeader_m.h"

using namespace omnetpp;
using namespace inet;

namespace secureaodv {

Define_Module(AodvSecurityGuard);

static constexpr int AODV_UDP_PORT = 654;
static constexpr uint32_t SAOD_MAGIC = 0x53414F44;
static constexpr B UDP_HDR_LEN = B(8);
static constexpr B RREP_CHUNK_LEN = B(20);
static constexpr B RREQ_CHUNK_LEN = B(24);
static constexpr B TRAILER_LEN = B(16);

AodvSecurityGuard::~AodvSecurityGuard() {
    if (networkProtocol != nullptr) {
        networkProtocol->unregisterHook(this);
    }
}

void AodvSecurityGuard::initialize(int stage) {
    cSimpleModule::initialize(stage);
    if (stage == INITSTAGE_LOCAL) {
        defenseEnabled = par("defenseEnabled").boolValue();
        groupKey = par("groupKey").stdstringValue();
        seqJumpThreshold = par("seqJumpThreshold").intValue();
        blockDuration = par("blockDuration");
        rreqIgnoreUntil = par("rreqIgnoreUntil");
        blackholeActive = par("blackholeActive").boolValue();
        blackholeStartTime = par("blackholeStartTime");
        blackholeSeqBoost = par("blackholeSeqBoost").intValue();
        spoofInvalidKey = par("spoofInvalidKey").boolValue();

        rrepHmacPassedSignal = registerSignal("rrepHmacPassed");
        rrepHmacDroppedSignal = registerSignal("rrepHmacDropped");
        rrepBlockedHopDroppedSignal = registerSignal("rrepBlockedHopDropped");
        blackholeSeqFlaggedSignal = registerSignal("blackholeSeqFlagged");
        nextHopBlockedSignal = registerSignal("nextHopBlocked");
        blackholeDataDroppedSignal = registerSignal("blackholeDataDropped");
    } else if (stage == INITSTAGE_NETWORK_LAYER) {
        networkProtocol = getModuleFromPar<INetfilter>(par("networkProtocolModule"), this);
        routingTable = getModuleFromPar<IRoutingTable>(par("routingTableModule"), this);
        cModule *probeMod = findModuleByPath(par("edgeProbeAppModule").stringValue());
        edgeProbeApp = dynamic_cast<EdgeProbeApp *>(probeMod);
        // Priority -10 ensures this security hook executes strictly before stock inet::aodv::Aodv (priority 0)
        networkProtocol->registerHook(-10, this);
    } else if (stage == INITSTAGE_APPLICATION_LAYER) {
        std::string edgeStr = par("edgeDestAddr").stdstringValue();
        if (!edgeStr.empty()) {
            edgeDestAddr = L3AddressResolver().resolve(edgeStr.c_str());
        }
    }
}

void AodvSecurityGuard::finish() {
    recordScalar("blockedNextHopEntries", static_cast<long>(blockedNextHops.size()));
}

uint64_t AodvSecurityGuard::computeRrepHmac(const Ptr<const inet::aodv::Rrep> &rrep,
                                            const std::string &keyStr) const {
    std::ostringstream oss;
    oss << rrep->getDestAddr().str() << "|"
        << rrep->getDestSeqNum() << "|"
        << rrep->getOriginatorAddr().str() << "|"
        << rrep->getHopCount();
    return SimpleHmacSha256::hmac64(keyStr, oss.str());
}

void AodvSecurityGuard::purgeExpiredBlocks() {
    simtime_t now = simTime();
    for (auto it = blockedNextHops.begin(); it != blockedNextHops.end();) {
        if (it->second <= now) {
            it = blockedNextHops.erase(it);
        } else {
            ++it;
        }
    }
}

bool AodvSecurityGuard::isBlocked(const L3Address &addr) const {
    auto it = blockedNextHops.find(addr);
    return it != blockedNextHops.end() && it->second > simTime();
}

L3Address AodvSecurityGuard::getCurrentNextHopTo(const L3Address &dest) const {
    if (routingTable == nullptr || dest.isUnspecified())
        return L3Address();
    IRoute *rt = routingTable->findBestMatchingRoute(dest);
    if (rt == nullptr)
        return L3Address();
    return rt->getNextHopAsGeneric();
}

bool AodvSecurityGuard::hasActiveRouteTo(const L3Address &dest) const {
    return !getCurrentNextHopTo(dest).isUnspecified();
}

void AodvSecurityGuard::updateTrustedEdgeSeq(uint32_t seqNum) {
    if (!hasTrustedEdgeSeq || static_cast<int32_t>(seqNum - lastTrustedEdgeSeq) >= 0) {
        lastTrustedEdgeSeq = seqNum;
        hasTrustedEdgeSeq = true;
    }
}

void AodvSecurityGuard::blockNextHop(const L3Address &nextHop, const char *reason) {
    if (nextHop.isUnspecified())
        return;
    blockedNextHops[nextHop] = simTime() + blockDuration;
    emit(nextHopBlockedSignal, 1L);
    EV_WARN << "[SIM t=" << simTime() << "] [AodvSecurityGuard] Blocked next hop " << nextHop
            << " until t=" << blockedNextHops[nextHop]
            << " reason=" << reason << "\n";

    // Purge any existing route to edgeDestAddr that still points through nextHop
    if (routingTable != nullptr && !edgeDestAddr.isUnspecified()) {
        for (int i = routingTable->getNumRoutes() - 1; i >= 0; --i) {
            IRoute *rt = routingTable->getRoute(i);
            if (rt != nullptr && rt->getDestinationAsGeneric() == edgeDestAddr &&
                rt->getNextHopAsGeneric() == nextHop) {
                routingTable->deleteRoute(rt);
                EV_WARN << "[SIM t=" << simTime() << "] [AodvSecurityGuard] Deleted stale route to "
                        << edgeDestAddr << " via blocked next hop " << nextHop << "\n";
            }
        }
    }
}

bool AodvSecurityGuard::blockCurrentNextHopTo(const L3Address &dest, const char *reason) {
    L3Address nh = getCurrentNextHopTo(dest);
    if (nh.isUnspecified())
        return false;
    blockNextHop(nh, reason);
    return true;
}

INetfilter::IHook::Result AodvSecurityGuard::datagramLocalOutHook(Packet *datagram) {
    if (datagram == nullptr)
        return ACCEPT;

    auto ipHdrPeek = datagram->peekAtFront<Ipv4Header>(b(-1), Chunk::PF_ALLOW_NULLPTR);
    if (!ipHdrPeek || ipHdrPeek->getProtocol() != &Protocol::udp)
        return ACCEPT;

    b ipLen = ipHdrPeek->getChunkLength();
    if (datagram->getDataLength() < ipLen + UDP_HDR_LEN + RREP_CHUNK_LEN)
        return ACCEPT;

    auto udpHdrPeek = datagram->peekDataAt<UdpHeader>(ipLen, UDP_HDR_LEN, Chunk::PF_ALLOW_NULLPTR);
    if (!udpHdrPeek || udpHdrPeek->getDestPort() != AODV_UDP_PORT)
        return ACCEPT;

    auto rrepPeek = datagram->peekDataAt<inet::aodv::Rrep>(ipLen + UDP_HDR_LEN, RREP_CHUNK_LEN, Chunk::PF_ALLOW_NULLPTR);
    if (!rrepPeek || rrepPeek->getPacketType() != inet::aodv::RREP)
        return ACCEPT;

    // Skip AODV HELLO messages (encoded as RREP with unspecified originatorAddr)
    if (rrepPeek->getOriginatorAddr().isUnspecified())
        return ACCEPT;

    // Pop mutable headers + RREP with explicit chunk lengths
    auto ipHdr = datagram->removeAtFront<Ipv4Header>(ipLen);
    auto udpHdr = datagram->removeAtFront<UdpHeader>(UDP_HDR_LEN);
    auto rrep = datagram->removeAtFront<inet::aodv::Rrep>(RREP_CHUNK_LEN);

    // Track N5's genuine live AODV destination sequence number
    if (edgeProbeApp != nullptr && edgeProbeApp->isEdgeRole() &&
        !edgeDestAddr.isUnspecified() && rrep->getDestAddr() == edgeDestAddr) {
        edgeProbeApp->updateEdgeLocalSeq(rrep->getDestSeqNum());
    }

    // Blackhole injection: inflate destSeqNum on RREP for edgeDestAddr once attack starts
    if (blackholeActive && simTime() >= blackholeStartTime &&
        !edgeDestAddr.isUnspecified() && rrep->getDestAddr() == edgeDestAddr) {
        uint32_t boosted = rrep->getDestSeqNum() + static_cast<uint32_t>(blackholeSeqBoost);
        rrep->setDestSeqNum(boosted);
        EV_WARN << "[SIM t=" << simTime() << "] [AodvSecurityGuard] Blackhole node inflated RREP destSeqNum to "
                << boosted << "\n";
    }

    // Attach hop-by-hop HMAC trailer when defenseEnabled or spoofer is active
    if (defenseEnabled || spoofInvalidKey) {
        std::string useKey = spoofInvalidKey ? "WRONG-EXTERNAL-ATTACKER-KEY" : groupKey;
        auto trailer = makeShared<RrepAuthTrailer>();
        trailer->setMagic(SAOD_MAGIC);
        trailer->setSignedHopCount(rrep->getHopCount());
        trailer->setHmac64(computeRrepHmac(rrep, useKey));

        datagram->insertAtFront(rrep);
        datagram->insertAtBack(trailer);

        udpHdr->setTotalLengthField(udpHdr->getTotalLengthField() + TRAILER_LEN);
        udpHdr->setCrcMode(CRC_DECLARED_CORRECT);
        udpHdr->setCrc(0);
        ipHdr->setTotalLengthField(ipHdr->getTotalLengthField() + TRAILER_LEN);
        ipHdr->setCrcMode(CRC_DECLARED_CORRECT);
        ipHdr->setCrc(0);
    } else {
        datagram->insertAtFront(rrep);
    }

    datagram->insertAtFront(udpHdr);
    datagram->insertAtFront(ipHdr);
    return ACCEPT;
}

INetfilter::IHook::Result AodvSecurityGuard::datagramPreRoutingHook(Packet *datagram) {
    if (datagram == nullptr)
        return ACCEPT;
    purgeExpiredBlocks();

    auto ipHdrPeek = datagram->peekAtFront<Ipv4Header>(b(-1), Chunk::PF_ALLOW_NULLPTR);
    if (!ipHdrPeek || ipHdrPeek->getProtocol() != &Protocol::udp)
        return ACCEPT;

    L3Address senderAddr = ipHdrPeek->getSrcAddress();
    b ipLen = ipHdrPeek->getChunkLength();
    if (datagram->getDataLength() < ipLen + UDP_HDR_LEN)
        return ACCEPT;

    auto udpHdrPeek = datagram->peekDataAt<UdpHeader>(ipLen, UDP_HDR_LEN, Chunk::PF_ALLOW_NULLPTR);
    if (!udpHdrPeek || udpHdrPeek->getDestPort() != AODV_UDP_PORT)
        return ACCEPT;

    // Deterministic primary-corridor convergence helper: backup relay ignores early RREQs
    if (rreqIgnoreUntil > 0 && simTime() < rreqIgnoreUntil &&
        datagram->getDataLength() >= ipLen + UDP_HDR_LEN + RREQ_CHUNK_LEN) {
        auto rreqPeek = datagram->peekDataAt<inet::aodv::Rreq>(ipLen + UDP_HDR_LEN, RREQ_CHUNK_LEN, Chunk::PF_ALLOW_NULLPTR);
        if (rreqPeek != nullptr && rreqPeek->getPacketType() == inet::aodv::RREQ) {
            EV_INFO << "[SIM t=" << simTime() << "] [AodvSecurityGuard] Backup relay delaying early RREQ from "
                    << senderAddr << " until t=" << rreqIgnoreUntil << "\n";
            return DROP;
        }
    }

    if (datagram->getDataLength() < ipLen + UDP_HDR_LEN + RREP_CHUNK_LEN)
        return ACCEPT;

    auto rrepPeek = datagram->peekDataAt<inet::aodv::Rrep>(ipLen + UDP_HDR_LEN, RREP_CHUNK_LEN, Chunk::PF_ALLOW_NULLPTR);
    if (!rrepPeek || rrepPeek->getPacketType() != inet::aodv::RREP)
        return ACCEPT;

    // Skip AODV HELLO messages (unspecified originatorAddr)
    if (rrepPeek->getOriginatorAddr().isUnspecified())
        return ACCEPT;

    // Step 0: Reject any RREP coming from a currently blocked next-hop (separate statistic from HMAC drops)
    if (defenseEnabled && isBlocked(senderAddr)) {
        EV_WARN << "[SIM t=" << simTime() << "] [AodvSecurityGuard] Dropping RREP from blocked next hop "
                << senderAddr << "\n";
        emit(rrepBlockedHopDroppedSignal, 1L);
        return DROP;
    }

    if (!defenseEnabled) {
        return ACCEPT;
    }

    // Pop IPv4 + UDP + RREP with explicit lengths so SequenceChunk splits accurately
    auto ipHdr = datagram->removeAtFront<Ipv4Header>(ipLen);
    auto udpHdr = datagram->removeAtFront<UdpHeader>(UDP_HDR_LEN);
    auto rrep = datagram->removeAtFront<inet::aodv::Rrep>(RREP_CHUNK_LEN);

    if (datagram->getDataLength() < TRAILER_LEN) {
        EV_WARN << "[SIM t=" << simTime() << "] [AodvSecurityGuard] Missing RrepAuthTrailer from "
                << senderAddr << " -> DROP\n";
        emit(rrepHmacDroppedSignal, 1L);
        return DROP;
    }

    auto trailer = datagram->removeAtFront<RrepAuthTrailer>(TRAILER_LEN);
    uint64_t expectedHmac = computeRrepHmac(rrep, groupKey);
    if (trailer->getMagic() != SAOD_MAGIC ||
        trailer->getSignedHopCount() != rrep->getHopCount() ||
        trailer->getHmac64() != expectedHmac) {
        EV_WARN << "[SIM t=" << simTime() << "] [AodvSecurityGuard] Invalid RREP group HMAC from "
                << senderAddr << " -> DROP\n";
        emit(rrepHmacDroppedSignal, 1L);
        return DROP;
    }

    emit(rrepHmacPassedSignal, 1L);

    // Step 2: Abnormal destination sequence jump check at origin (N0) for edgeDestAddr (N5)
    if (edgeProbeApp != nullptr && edgeProbeApp->isOriginRole() &&
        !edgeDestAddr.isUnspecified() && rrep->getDestAddr() == edgeDestAddr) {
        uint32_t rrepSeq = rrep->getDestSeqNum();
        if (hasTrustedEdgeSeq) {
            int32_t delta = static_cast<int32_t>(rrepSeq - lastTrustedEdgeSeq);
            if (delta > seqJumpThreshold) {
                emit(blackholeSeqFlaggedSignal, 1L);
                if (hasActiveRouteTo(edgeDestAddr)) {
                    EV_WARN << "[SIM t=" << simTime() << "] [AodvSecurityGuard] Abnormal destSeqNum jump delta="
                            << delta << " from " << senderAddr
                            << " (claimed=" << rrepSeq << ", trusted=" << lastTrustedEdgeSeq
                            << "); holding RREP and requesting N5 verification\n";
                    edgeProbeApp->requestSeqVerification(senderAddr, rrepSeq);
                    return DROP;  // Do not overwrite healthy existing route
                } else {
                    EV_WARN << "[SIM t=" << simTime() << "] [AodvSecurityGuard] Cold-start abnormal destSeqNum jump delta="
                            << delta << " from " << senderAddr
                            << "; allowing provisionally for 1 Hz probe fallback\n";
                }
            } else if (delta >= 0) {
                updateTrustedEdgeSeq(rrepSeq);
            }
        } else {
            updateTrustedEdgeSeq(rrepSeq);
        }
    }

    // Strip 16-byte trailer cleanly and keep declared CRC mode consistent for PcapRecorder
    udpHdr->setTotalLengthField(udpHdr->getTotalLengthField() - TRAILER_LEN);
    udpHdr->setCrcMode(CRC_DECLARED_CORRECT);
    udpHdr->setCrc(0);
    ipHdr->setTotalLengthField(ipHdr->getTotalLengthField() - TRAILER_LEN);
    ipHdr->setCrcMode(CRC_DECLARED_CORRECT);
    ipHdr->setCrc(0);

    datagram->insertAtFront(rrep);
    datagram->insertAtFront(udpHdr);
    datagram->insertAtFront(ipHdr);
    return ACCEPT;
}

INetfilter::IHook::Result AodvSecurityGuard::datagramForwardHook(Packet *datagram) {
    if (datagram == nullptr)
        return ACCEPT;

    // Blackhole relay: forward AODV control packets (UDP 654), drop forwarded data & probes
    if (blackholeActive && simTime() >= blackholeStartTime) {
        auto ipHdr = datagram->peekAtFront<Ipv4Header>(b(-1), Chunk::PF_ALLOW_NULLPTR);
        if (ipHdr != nullptr) {
            bool isAodvCtrl = false;
            if (ipHdr->getProtocol() == &Protocol::udp &&
                datagram->getDataLength() >= ipHdr->getChunkLength() + UDP_HDR_LEN) {
                auto udpHdr = datagram->peekDataAt<UdpHeader>(ipHdr->getChunkLength(), UDP_HDR_LEN, Chunk::PF_ALLOW_NULLPTR);
                if (udpHdr != nullptr && udpHdr->getDestPort() == AODV_UDP_PORT) {
                    isAodvCtrl = true;
                }
            }
            if (!isAodvCtrl) {
                emit(blackholeDataDroppedSignal, 1L);
                EV_WARN << "[SIM t=" << simTime() << "] [AodvSecurityGuard] Blackhole node dropping forwarded data packet to "
                        << ipHdr->getDestAddress() << "\n";
                return DROP;
            }
        }
    }
    return ACCEPT;
}

}  // namespace secureaodv
