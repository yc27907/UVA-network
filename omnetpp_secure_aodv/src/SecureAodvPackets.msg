import inet.common.INETDefs;
import inet.common.packet.chunk.Chunk;
import inet.networklayer.common.L3Address;

namespace secureaodv;

// Appended to AODV RREP packets by AodvSecurityGuard (hop-by-hop group HMAC)
class RrepAuthTrailer extends inet::FieldsChunk
{
    chunkLength = inet::B(16);
    uint32_t magic = 0x53414F44;    // "SAOD"
    uint32_t signedHopCount = 0;
    uint64_t hmac64 = 0;
}

enum EdgeSecMsgType
{
    EDGE_PROBE_REQ  = 1;
    EDGE_PROBE_ACK  = 2;
    EDGE_VERIFY_REQ = 3;
    EDGE_VERIFY_ACK = 4;
}

// UDP 9001 authenticated end-to-end probe & N5 sequence verification packet
class EdgeSecPacket extends inet::FieldsChunk
{
    chunkLength = inet::B(40);
    int msgType = EDGE_PROBE_REQ;
    uint32_t seqOrNonce = 0;
    inet::L3Address candidateAddr;
    uint32_t claimedSeq = 0;
    uint32_t actualSeq = 0;
    simtime_t sendTime = 0;
    uint64_t mac64 = 0;
}
