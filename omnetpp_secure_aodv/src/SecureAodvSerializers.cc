#include "SecureAodvSerializers.h"
#include "SecureAodvPackets_m.h"

#include "inet/common/packet/serializer/ChunkSerializerRegistry.h"
#include "inet/networklayer/contract/ipv4/Ipv4Address.h"

using namespace inet;

namespace secureaodv {

Register_Serializer(RrepAuthTrailer, RrepAuthTrailerSerializer);
Register_Serializer(EdgeSecPacket, EdgeSecPacketSerializer);

void RrepAuthTrailerSerializer::serialize(MemoryOutputStream &stream,
                                          const Ptr<const Chunk> &chunk) const
{
    const auto &trailer = staticPtrCast<const RrepAuthTrailer>(chunk);
    stream.writeUint32Be(trailer->getMagic());
    stream.writeUint32Be(trailer->getSignedHopCount());
    stream.writeUint64Be(trailer->getHmac64());
}

const Ptr<Chunk> RrepAuthTrailerSerializer::deserialize(MemoryInputStream &stream) const
{
    auto trailer = makeShared<RrepAuthTrailer>();
    trailer->setMagic(stream.readUint32Be());
    trailer->setSignedHopCount(stream.readUint32Be());
    trailer->setHmac64(stream.readUint64Be());
    return trailer;
}

void EdgeSecPacketSerializer::serialize(MemoryOutputStream &stream,
                                        const Ptr<const Chunk> &chunk) const
{
    const auto &pkt = staticPtrCast<const EdgeSecPacket>(chunk);
    // Exact 40 bytes layout:
    //   4 (msgType) + 4 (seqOrNonce) + 4 (candidateIpv4) + 4 (claimedSeq)
    //   + 4 (actualSeq) + 8 (sendTimeUs) + 8 (mac64) + 4 (reserved) = 40 B
    stream.writeUint32Be(static_cast<uint32_t>(pkt->getMsgType()));
    stream.writeUint32Be(pkt->getSeqOrNonce());

    const L3Address &cand = pkt->getCandidateAddr();
    if (cand.getType() == L3Address::IPv4) {
        stream.writeIpv4Address(cand.toIpv4());
    } else {
        stream.writeIpv4Address(Ipv4Address::UNSPECIFIED_ADDRESS);
    }

    stream.writeUint32Be(pkt->getClaimedSeq());
    stream.writeUint32Be(pkt->getActualSeq());
    stream.writeUint64Be(static_cast<uint64_t>(pkt->getSendTime().inUnit(SIMTIME_US)));
    stream.writeUint64Be(pkt->getMac64());
    stream.writeUint32Be(0);
}

const Ptr<Chunk> EdgeSecPacketSerializer::deserialize(MemoryInputStream &stream) const
{
    auto pkt = makeShared<EdgeSecPacket>();
    pkt->setMsgType(static_cast<int>(stream.readUint32Be()));
    pkt->setSeqOrNonce(stream.readUint32Be());

    Ipv4Address cand = stream.readIpv4Address();
    if (cand.isUnspecified()) {
        pkt->setCandidateAddr(L3Address());
    } else {
        pkt->setCandidateAddr(L3Address(cand));
    }

    pkt->setClaimedSeq(stream.readUint32Be());
    pkt->setActualSeq(stream.readUint32Be());
    uint64_t sendTimeUs = stream.readUint64Be();
    pkt->setSendTime(SimTime(static_cast<int64_t>(sendTimeUs), SIMTIME_US));
    pkt->setMac64(stream.readUint64Be());
    (void)stream.readUint32Be();  // reserved
    return pkt;
}

}  // namespace secureaodv
