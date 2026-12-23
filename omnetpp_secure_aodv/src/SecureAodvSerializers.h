#ifndef SECUREAODV_SERIALIZERS_H
#define SECUREAODV_SERIALIZERS_H

#include "inet/common/packet/serializer/FieldsChunkSerializer.h"

namespace secureaodv {

// Binary serializer for RrepAuthTrailer (exact 16 bytes) so INET PcapRecorder works cleanly.
class RrepAuthTrailerSerializer : public inet::FieldsChunkSerializer
{
  protected:
    virtual void serialize(inet::MemoryOutputStream &stream,
                           const inet::Ptr<const inet::Chunk> &chunk) const override;
    virtual const inet::Ptr<inet::Chunk> deserialize(inet::MemoryInputStream &stream) const override;

  public:
    RrepAuthTrailerSerializer() : FieldsChunkSerializer() {}
};

// Binary serializer for EdgeSecPacket (exact 40 bytes) so INET PcapRecorder works cleanly.
class EdgeSecPacketSerializer : public inet::FieldsChunkSerializer
{
  protected:
    virtual void serialize(inet::MemoryOutputStream &stream,
                           const inet::Ptr<const inet::Chunk> &chunk) const override;
    virtual const inet::Ptr<inet::Chunk> deserialize(inet::MemoryInputStream &stream) const override;

  public:
    EdgeSecPacketSerializer() : FieldsChunkSerializer() {}
};

}  // namespace secureaodv

#endif  // SECUREAODV_SERIALIZERS_H
