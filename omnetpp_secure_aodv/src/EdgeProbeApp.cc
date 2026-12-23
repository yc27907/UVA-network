#include "EdgeProbeApp.h"
#include "AodvSecurityGuard.h"
#include "SimpleHmacSha256.h"

#include <sstream>

#include "inet/common/ModuleAccess.h"
#include "inet/common/packet/Packet.h"
#include "inet/networklayer/common/L3AddressResolver.h"
#include "inet/networklayer/common/L3AddressTag_m.h"
#include "inet/routing/aodv/AodvControlPackets_m.h"

using namespace omnetpp;
using namespace inet;

namespace secureaodv {

Define_Module(EdgeProbeApp);

static constexpr int AODV_UDP_PORT = 654;

EdgeProbeApp::~EdgeProbeApp() {
    cancelAndDelete(probeTimer);
    cancelAndDelete(probeTimeoutTimer);
    cancelAndDelete(spoofTimer);
}

void EdgeProbeApp::initialize(int stage) {
    ApplicationBase::initialize(stage);
    if (stage == INITSTAGE_LOCAL) {
        role = par("role").stdstringValue();
        localPort = par("localPort").intValue();
        destPort = par("destPort").intValue();
        pairwiseKey = par("pairwiseKey").stdstringValue();
        defenseEnabled = par("defenseEnabled").boolValue();

        probeStartTime = par("probeStartTime");
        probeInterval = par("probeInterval");
        probeTimeout = par("probeTimeout");
        maxConsecutiveTimeouts = par("maxConsecutiveTimeouts").intValue();

        spoofStartTime = par("spoofStartTime");
        spoofInterval = par("spoofInterval");
        spoofCount = par("spoofCount").intValue();

        probeSentSignal = registerSignal("probeSent");
        probeAckedSignal = registerSignal("probeAcked");
        probeRttSignal = registerSignal("probeRtt");
        probeTimeoutSignal = registerSignal("probeTimeoutCount");
        routeSwitchSignal = registerSignal("routeSwitchTriggered");
        verifyDisprovedSignal = registerSignal("verifyDisproved");
        activeNextHopIdSignal = registerSignal("activeNextHopId");

        probeTimer = new cMessage("probeTimer");
        probeTimeoutTimer = new cMessage("probeTimeoutTimer");
        spoofTimer = new cMessage("spoofTimer");
    } else if (stage == INITSTAGE_APPLICATION_LAYER) {
        cModule *guardMod = findModuleByPath(par("securityGuardModule").stringValue());
        secGuard = dynamic_cast<AodvSecurityGuard *>(guardMod);

        std::string destStr = par("destAddr").stdstringValue();
        if (!destStr.empty())
            destAddr = L3AddressResolver().resolve(destStr.c_str());

        std::string targetOriginStr = par("spoofTargetOrigin").stdstringValue();
        if (!targetOriginStr.empty())
            spoofTargetOrigin = L3AddressResolver().resolve(targetOriginStr.c_str());

        std::string claimedDestStr = par("spoofClaimedDest").stdstringValue();
        if (!claimedDestStr.empty())
            spoofClaimedDest = L3AddressResolver().resolve(claimedDestStr.c_str());
    }
}

void EdgeProbeApp::handleStartOperation(LifecycleOperation *operation) {
    if (role == "origin" || role == "edge") {
        socket.setOutputGate(gate("socketOut"));
        socket.bind(localPort);
        socket.setCallback(this);
    }
    if (role == "origin") {
        scheduleAt(probeStartTime, probeTimer);
    } else if (role == "spoofer" || role == "seq_attacker") {
        spoofSocket.setOutputGate(gate("socketOut"));
        spoofSocket.bind(1654);
        spoofSocket.setCallback(this);
        scheduleAt(spoofStartTime, spoofTimer);
    }
}

void EdgeProbeApp::handleStopOperation(LifecycleOperation *operation) {
    cancelEvent(probeTimer);
    cancelEvent(probeTimeoutTimer);
    cancelEvent(spoofTimer);
    if (role == "origin" || role == "edge")
        socket.close();
    if (role == "spoofer" || role == "seq_attacker")
        spoofSocket.close();
}

void EdgeProbeApp::handleCrashOperation(LifecycleOperation *operation) {
    cancelEvent(probeTimer);
    cancelEvent(probeTimeoutTimer);
    cancelEvent(spoofTimer);
    if (role == "origin" || role == "edge")
        socket.destroy();
    if (role == "spoofer" || role == "seq_attacker")
        spoofSocket.destroy();
}

void EdgeProbeApp::updateEdgeLocalSeq(uint32_t seq) {
    if (static_cast<int32_t>(seq - edgeLocalSeq) > 0) {
        edgeLocalSeq = seq;
    }
}

long EdgeProbeApp::extractLastOctet(const L3Address &addr) const {
    if (addr.isUnspecified() || addr.getType() != L3Address::IPv4)
        return 0L;
    return static_cast<long>(addr.toIpv4().getDByte(3));
}

void EdgeProbeApp::emitActiveNextHop() {
    if (secGuard == nullptr || role != "origin")
        return;
    L3Address nh = secGuard->getCurrentNextHopTo(destAddr);
    emit(activeNextHopIdSignal, extractLastOctet(nh));
}

uint64_t EdgeProbeApp::computeEdgeMac(const Ptr<const EdgeSecPacket> &pkt) const {
    std::ostringstream oss;
    oss << pkt->getMsgType() << "|"
        << pkt->getSeqOrNonce() << "|"
        << pkt->getCandidateAddr().str() << "|"
        << pkt->getClaimedSeq() << "|"
        << pkt->getActualSeq();
    return SimpleHmacSha256::hmac64(pairwiseKey, oss.str());
}

void EdgeProbeApp::sendProbe() {
    emitActiveNextHop();
    auto payload = makeShared<EdgeSecPacket>();
    payload->setMsgType(EDGE_PROBE_REQ);
    payload->setSeqOrNonce(nextProbeSeq);
    payload->setSendTime(simTime());
    payload->setMac64(computeEdgeMac(payload));

    auto *pk = new Packet("EdgeProbeReq");
    pk->insertAtBack(payload);
    socket.sendTo(pk, destAddr, destPort);

    inflightProbeSeq = nextProbeSeq++;
    awaitingProbeAck = true;
    emit(probeSentSignal, 1L);

    cancelEvent(probeTimeoutTimer);
    scheduleAt(simTime() + probeTimeout, probeTimeoutTimer);
}

void EdgeProbeApp::handleProbeTimeout() {
    if (!awaitingProbeAck)
        return;
    awaitingProbeAck = false;
    consecutiveTimeouts++;
    totalTimeouts++;
    emit(probeTimeoutSignal, 1L);

    L3Address curNh = (secGuard != nullptr) ? secGuard->getCurrentNextHopTo(destAddr) : L3Address();
    EV_WARN << "[SIM t=" << simTime() << "] [EdgeProbeApp] Probe seq=" << inflightProbeSeq
            << " timed out via nextHop=" << curNh
            << " (" << consecutiveTimeouts << "/" << maxConsecutiveTimeouts << ")\n";

    if (defenseEnabled && consecutiveTimeouts >= maxConsecutiveTimeouts) {
        if (secGuard != nullptr) {
            bool switched = secGuard->blockCurrentNextHopTo(destAddr, "consecutive_probe_timeout");
            if (switched) {
                switches++;
                emit(routeSwitchSignal, 1L);
                emitActiveNextHop();
                EV_WARN << "[SIM t=" << simTime() << "] [EdgeProbeApp] Route switch triggered -> discovering backup corridor\n";
            }
        }
        consecutiveTimeouts = 0;
        // Immediately trigger a fresh probe to drive AODV route discovery on backup corridor
        cancelEvent(probeTimer);
        scheduleAt(simTime() + 0.05, probeTimer);
    }
}

void EdgeProbeApp::requestSeqVerification(const L3Address &candidateAddr, uint32_t claimedSeq) {
    Enter_Method("requestSeqVerification");
    if (role != "origin" || !defenseEnabled)
        return;
    for (auto it = pendingVerifies.begin(); it != pendingVerifies.end(); ) {
        if (simTime() - it->second.sentAt > probeTimeout)
            it = pendingVerifies.erase(it);
        else
            ++it;
    }
    uint32_t nonce = nextVerifyNonce++;
    pendingVerifies[nonce] = PendingVerify{candidateAddr, claimedSeq, simTime()};

    auto payload = makeShared<EdgeSecPacket>();
    payload->setMsgType(EDGE_VERIFY_REQ);
    payload->setSeqOrNonce(nonce);
    payload->setCandidateAddr(candidateAddr);
    payload->setClaimedSeq(claimedSeq);
    payload->setSendTime(simTime());
    payload->setMac64(computeEdgeMac(payload));

    auto *pk = new Packet("EdgeVerifyReq");
    pk->insertAtBack(payload);
    socket.sendTo(pk, destAddr, destPort);
    EV_INFO << "[SIM t=" << simTime() << "] [EdgeProbeApp] Sent VerifyReq nonce=" << nonce
            << " candidate=" << candidateAddr << " claimedSeq=" << claimedSeq << "\n";
}

void EdgeProbeApp::sendSpoofedRrep() {
    if (spoofSent >= spoofCount)
        return;
    auto rrep = makeShared<inet::aodv::Rrep>();
    rrep->setPacketType(inet::aodv::RREP);
    rrep->setChunkLength(B(20));
    rrep->setHopCount(1);
    rrep->setDestAddr(spoofClaimedDest);
    rrep->setDestSeqNum(999);
    rrep->setOriginatorAddr(spoofTargetOrigin);
    rrep->setLifeTime(10.0);

    const char *pktName = (role == "seq_attacker") ? "InflatedSeqRREP" : "SpoofedRREP";
    auto *pk = new Packet(pktName);
    pk->insertAtBack(rrep);
    spoofSocket.sendTo(pk, spoofTargetOrigin, AODV_UDP_PORT);
    spoofSent++;
    EV_WARN << "[SIM t=" << simTime() << "] [EdgeProbeApp] "
            << ((role == "seq_attacker") ? "Compromised relay N3" : "External spoofer N6")
            << " injected " << pktName << " #" << spoofSent
            << " (destSeqNum=999) toward " << spoofTargetOrigin << "\n";
}

void EdgeProbeApp::handleMessageWhenUp(cMessage *msg) {
    if (msg == probeTimer) {
        simtime_t stop = par("probeStopTime");
        if (stop < SIMTIME_ZERO || simTime() < stop) {
            sendProbe();
            scheduleAt(simTime() + probeInterval, probeTimer);
        }
    } else if (msg == probeTimeoutTimer) {
        handleProbeTimeout();
    } else if (msg == spoofTimer) {
        sendSpoofedRrep();
        if (spoofSent < spoofCount) {
            scheduleAt(simTime() + spoofInterval, spoofTimer);
        }
    } else if (role == "spoofer" || role == "seq_attacker") {
        spoofSocket.processMessage(msg);
    } else {
        socket.processMessage(msg);
    }
}

void EdgeProbeApp::socketDataArrived(UdpSocket *sock, Packet *packet) {
    auto srcInd = packet->findTag<L3AddressInd>();
    L3Address srcAddr = srcInd ? srcInd->getSrcAddress() : L3Address();

    auto rx = packet->peekAtFront<EdgeSecPacket>(b(-1), Chunk::PF_ALLOW_NULLPTR);
    if (!rx) {
        delete packet;
        return;
    }

    // Verify N0-N5 pairwise MAC before trusting any probe/verify message
    if (computeEdgeMac(rx) != rx->getMac64()) {
        EV_WARN << "[SIM t=" << simTime() << "] [EdgeProbeApp] Invalid pairwise MAC from " << srcAddr << " -> DROP\n";
        delete packet;
        return;
    }

    if (role == "edge") {
        auto reply = makeShared<EdgeSecPacket>();
        reply->setSeqOrNonce(rx->getSeqOrNonce());
        reply->setCandidateAddr(rx->getCandidateAddr());
        reply->setClaimedSeq(rx->getClaimedSeq());
        reply->setActualSeq(edgeLocalSeq);
        reply->setSendTime(rx->getSendTime());
        if (rx->getMsgType() == EDGE_PROBE_REQ) {
            reply->setMsgType(EDGE_PROBE_ACK);
            reply->setMac64(computeEdgeMac(reply));
            auto *outPk = new Packet("EdgeProbeAck");
            outPk->insertAtBack(reply);
            socket.sendTo(outPk, srcAddr, localPort);
        } else if (rx->getMsgType() == EDGE_VERIFY_REQ) {
            reply->setMsgType(EDGE_VERIFY_ACK);
            reply->setMac64(computeEdgeMac(reply));
            auto *outPk = new Packet("EdgeVerifyAck");
            outPk->insertAtBack(reply);
            socket.sendTo(outPk, srcAddr, localPort);
            EV_INFO << "[SIM t=" << simTime() << "] [EdgeProbeApp] N5 replied VerifyAck nonce="
                    << rx->getSeqOrNonce() << " actualSeq=" << edgeLocalSeq << "\n";
        }
    } else if (role == "origin") {
        if (rx->getMsgType() == EDGE_PROBE_ACK && srcAddr == destAddr && awaitingProbeAck &&
            rx->getSeqOrNonce() == inflightProbeSeq) {
            awaitingProbeAck = false;
            consecutiveTimeouts = 0;
            cancelEvent(probeTimeoutTimer);
            double rtt = (simTime() - rx->getSendTime()).dbl();
            acknowledged++;
            emit(probeAckedSignal, 1L);
            emit(probeRttSignal, rtt);
            emitActiveNextHop();
            L3Address nh = (secGuard != nullptr) ? secGuard->getCurrentNextHopTo(destAddr) : L3Address();
            EV_INFO << "[SIM t=" << simTime() << "] [EdgeProbeApp] ProbeAck seq=" << rx->getSeqOrNonce()
                    << " via nextHop=" << nh << " rtt=" << (rtt * 1000.0) << "ms actualN5Seq=" << rx->getActualSeq() << "\n";
            if (secGuard != nullptr && rx->getActualSeq() > 0) {
                secGuard->updateTrustedEdgeSeq(rx->getActualSeq());
            }
        } else if (rx->getMsgType() == EDGE_VERIFY_ACK) {
            auto it = pendingVerifies.find(rx->getSeqOrNonce());
            if (it != pendingVerifies.end() && srcAddr == destAddr &&
                rx->getCandidateAddr() == it->second.candidateAddr &&
                rx->getClaimedSeq() == it->second.claimedSeq &&
                simTime() - it->second.sentAt <= probeTimeout) {
                const PendingVerify pv = it->second;
                pendingVerifies.erase(it);
                uint32_t actualN5Seq = rx->getActualSeq();
                if (secGuard != nullptr) {
                    secGuard->updateTrustedEdgeSeq(actualN5Seq);
                    if (static_cast<int32_t>(pv.claimedSeq - actualN5Seq) > 0) {
                        emit(verifyDisprovedSignal, 1L);
                        EV_WARN << "[SIM t=" << simTime() << "] [EdgeProbeApp] N5 VerifyAck DISPROVED candidate="
                                << pv.candidateAddr << " claimedSeq=" << pv.claimedSeq
                                << " > actualN5Seq=" << actualN5Seq << " -> BLOCKING\n";
                        secGuard->blockNextHop(pv.candidateAddr, "n5_receipt_disproved_seq");
                    }
                }
            }
        }
    }

    delete packet;
}

// Draw the corridor selected by the live routing table, never a time-based replay.
void EdgeProbeApp::refreshDisplay() const {
    if (!isOriginRole() || !secGuard || destAddr.isUnspecified())
        return;
    auto canvas = getParentModule()->getParentModule()->getCanvas();
    auto upper = dynamic_cast<cPolylineFigure *>(canvas->getFigure("primary"));
    auto lower = dynamic_cast<cPolylineFigure *>(canvas->getFigure("backup"));
    auto state = dynamic_cast<cTextFigure *>(canvas->getFigure("state"));
    auto stats = dynamic_cast<cTextFigure *>(canvas->getFigure("stats"));
    if (!upper || !lower || !state || !stats)
        return;
    long hop = extractLastOctet(secGuard->getCurrentNextHopTo(destAddr));
    const char *color = consecutiveTimeouts ? "#BA402D" : hop == 4 ? "#00796B" : "#214B82";
    upper->setLineColor(hop == 2 ? color : "#CBD6E2");
    lower->setLineColor(hop == 4 ? color : "#CBD6E2");
    state->setColor(color);
    state->setText(hop == 2 ? "N0  >  N1  >  N2  >  N5" :
                   hop == 4 ? "N0  >  N3  >  N4  >  N5" : "AODV  /  NO ROUTE");
    std::ostringstream s;
    s << "Probe ACK  " << acknowledged << "     |     Timeouts  " << totalTimeouts
      << "     |     Route switches  " << switches;
    stats->setText(s.str().c_str());
}

void EdgeProbeApp::finish() {
    ApplicationBase::finish();
    recordScalar("spoofSent", spoofSent);
}

}  // namespace secureaodv
