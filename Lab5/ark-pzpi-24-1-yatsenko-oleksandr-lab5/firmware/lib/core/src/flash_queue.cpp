#include "flash_queue.h"

namespace parcel {

uint16_t crc16(const void* data, size_t size) {
    const uint8_t* p = static_cast<const uint8_t*>(data);
    uint16_t crc = 0xFFFF;
    while (size--) {
        crc ^= static_cast<uint16_t>(*p++) << 8;
        for (int i = 0; i < 8; ++i) crc = (crc & 0x8000) ? (crc << 1) ^ 0x1021 : crc << 1;
    }
    return crc;
}

bool FlashQueue::saveHeader() {
    // Two copies are written in turn: a power loss during a write does not affect the previous one.
    ++header_.generation;
    header_.reserved = 0;
    header_.crc = crc16(&header_, offsetof(Header, crc));
    return storage_.write((header_.generation % 2) * sizeof(Header), &header_, sizeof(Header));
}

bool FlashQueue::readSlot(uint32_t seq, Record& out) const {
    return storage_.read(slotOffset(seq), &out, sizeof(out)) && out.seq == seq &&
           out.crc == crc16(&out, offsetof(Record, crc));
}

bool FlashQueue::open(bool& formatted) {
    bool found = false;
    for (uint32_t i = 0; i < 2; ++i) {
        Header h;
        if (!storage_.read(i * sizeof(Header), &h, sizeof(h))) continue;
        if (h.generation == 0 || h.crc != crc16(&h, offsetof(Header, crc))) continue;
        if (!found || h.generation > header_.generation) header_ = h;
        found = true;
    }
    formatted = !found;
    if (!found) {
        header_ = Header();
        tail_ = 0;
        const Record empty = {};
        for (uint32_t i = 0; i < capacity_; ++i) {
            // Slots that are already empty are skipped: writing to flash is slow.
            Record r;
            if (storage_.read(slotOffset(i + 1), &r, sizeof(r)) && r.seq == 0) continue;
            if (!storage_.write(slotOffset(i + 1), &empty, sizeof(empty))) return false;
        }
        return saveHeader();
    }
    tail_ = header_.acked;
    for (uint32_t i = 0; i < capacity_; ++i) {
        Record r;
        const uint32_t offset = 2 * sizeof(Header) + i * sizeof(Record);
        if (!storage_.read(offset, &r, sizeof(r)) || r.seq == 0 || (r.seq - 1) % capacity_ != i) continue;
        if (r.crc == crc16(&r, offsetof(Record, crc)) && r.seq > tail_) tail_ = r.seq;
    }
    return true;
}

bool FlashQueue::push(Record& record) {
    const bool full = size() == capacity_;
    record.seq = tail_ + 1;
    record.crc = crc16(&record, offsetof(Record, crc));
    if (!storage_.write(slotOffset(record.seq), &record, sizeof(record))) return false;
    ++tail_;
    if (full) ++dropped_;
    return true;
}

bool FlashQueue::peek(uint32_t index, Record& out) const {
    return index < size() && readSlot(head() + index + 1, out);
}

bool FlashQueue::ack(uint32_t uptoSeq) {
    if (uptoSeq > tail_ || uptoSeq <= header_.acked) return uptoSeq == header_.acked;
    header_.acked = uptoSeq;
    return saveHeader();
}

bool FlashQueue::setLogId(uint32_t logId) {
    header_.logId = logId;
    return saveHeader();
}

}  // namespace parcel
