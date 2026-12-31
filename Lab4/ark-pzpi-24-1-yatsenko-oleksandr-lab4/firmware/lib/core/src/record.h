#pragma once
#include <cstddef>
#include <cstdint>

namespace parcel {

enum class Kind : uint8_t { Shock = 1, Open, Close, LowBattery, Boot, Temperature };

// Buffer record: exactly 24 bytes, the same layout in RAM and in flash.
struct Record {
    uint32_t seq;       // number in the queue, starts from 1
    uint32_t ts;        // Unix time, or 0 if the clock is not synchronised yet
    uint32_t uptimeS;   // seconds since power-on: used to restore ts later
    uint16_t boot;      // number of the power-on that uptimeS belongs to
    Kind kind;
    uint8_t reserved;
    int16_t value;      // hundredths of g or °C
    uint16_t durationMs;
    uint16_t reserved2;
    uint16_t crc;
};
static_assert(sizeof(Record) == 24, "Record must stay 24 bytes");

uint16_t crc16(const void* data, size_t size);  // CRC-16/CCITT-FALSE

}  // namespace parcel
