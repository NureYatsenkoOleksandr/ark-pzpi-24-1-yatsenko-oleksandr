#pragma once
#include "record.h"

namespace parcel {

// Random access storage: LittleFS files on ESP32, an array in tests.
class IStorage {
public:
    virtual ~IStorage() {}
    virtual bool read(uint32_t offset, void* data, size_t size) = 0;
    virtual bool write(uint32_t offset, const void* data, size_t size) = 0;
};

// Ring queue that survives a power loss.
// A record is dropped only after the server confirms it, or when the queue is full (the oldest one).
class FlashQueue {
public:
    FlashQueue(IStorage& storage, uint32_t capacity) : storage_(storage), capacity_(capacity) {}

    // Restores the state after a restart. formatted = true if there was no data or the header was damaged.
    bool open(bool& formatted);
    bool push(Record& record);                     // fills in seq and crc
    bool peek(uint32_t index, Record& out) const;  // index counts from the oldest unconfirmed record
    uint32_t seqAt(uint32_t index) const { return head() + index + 1; }
    bool ack(uint32_t uptoSeq);
    bool setLogId(uint32_t logId);

    uint32_t size() const { return tail_ - head(); }
    uint32_t capacity() const { return capacity_; }
    uint32_t dropped() const { return dropped_; }
    uint32_t logId() const { return header_.logId; }
    static uint32_t storageSize(uint32_t capacity) { return 2 * sizeof(Header) + capacity * sizeof(Record); }

private:
    struct Header {
        uint32_t logId, acked, generation;
        uint16_t reserved, crc;
    };
    uint32_t head() const { return tail_ - header_.acked > capacity_ ? tail_ - capacity_ : header_.acked; }
    uint32_t slotOffset(uint32_t seq) const {
        return 2 * sizeof(Header) + ((seq - 1) % capacity_) * sizeof(Record);
    }
    bool readSlot(uint32_t seq, Record& out) const;
    bool saveHeader();

    IStorage& storage_;
    uint32_t capacity_;
    Header header_ = {};
    uint32_t tail_ = 0;  // number of the last written record
    uint32_t dropped_ = 0;
};

}  // namespace parcel
