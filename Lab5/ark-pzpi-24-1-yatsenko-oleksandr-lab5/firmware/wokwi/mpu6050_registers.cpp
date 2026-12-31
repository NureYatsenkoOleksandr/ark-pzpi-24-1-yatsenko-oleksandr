// Wokwi does not simulate the FIFO of MPU6050, so the current value is read from the registers
// and repeated for the time that has passed since the previous read (500 samples per second).
#include <Wire.h>

#include "mpu6050.h"

namespace {
constexpr uint8_t kAddress = 0x68;
constexpr uint8_t kAccelConfig = 0x1C, kAccelData = 0x3B, kPwrMgmt1 = 0x6B, kWhoAmI = 0x75;
constexpr float kLsbPerG = 2048.0f;  // range ±16 g
constexpr uint32_t kSampleMs = 2;
}  // namespace

bool Mpu6050::write(uint8_t reg, uint8_t value) {
    Wire.beginTransmission(kAddress);
    Wire.write(reg);
    Wire.write(value);
    return Wire.endTransmission() == 0;
}

bool Mpu6050::read(uint8_t reg, uint8_t* data, size_t size) {
    Wire.beginTransmission(kAddress);
    Wire.write(reg);
    if (Wire.endTransmission(false) != 0) return false;
    if (Wire.requestFrom(kAddress, static_cast<uint8_t>(size)) != size) return false;
    return Wire.readBytes(data, size) == size;
}

bool Mpu6050::begin() {
    uint8_t id = 0;
    return read(kWhoAmI, &id, 1) && id == kAddress && write(kPwrMgmt1, 0x00) && write(kAccelConfig, 0x18);
}

int Mpu6050::readFifo(Sample* out, int capacity) {
    static uint32_t readAt = millis();
    const int samples = min<int>((millis() - readAt) / kSampleMs, capacity);
    if (samples == 0) return 0;
    readAt = millis();
    uint8_t p[6];
    if (!read(kAccelData, p, sizeof(p))) return -1;
    auto axis = [&p](int k) { return static_cast<int16_t>((p[k] << 8) | p[k + 1]) / kLsbPerG; };
    for (int i = 0; i < samples; ++i) out[i] = Sample{axis(0), axis(2), axis(4)};
    return samples;
}
