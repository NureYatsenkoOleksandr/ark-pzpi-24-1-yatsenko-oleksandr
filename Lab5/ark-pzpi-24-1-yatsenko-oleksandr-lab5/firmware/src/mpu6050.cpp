#include "mpu6050.h"

#include <Wire.h>

namespace {
constexpr uint8_t kAddress = 0x68;
constexpr uint8_t kSmplrtDiv = 0x19, kConfig = 0x1A, kAccelConfig = 0x1C, kFifoEn = 0x23, kIntStatus = 0x3A,
                  kUserCtrl = 0x6A, kPwrMgmt1 = 0x6B, kPwrMgmt2 = 0x6C, kFifoCount = 0x72, kFifoData = 0x74,
                  kWhoAmI = 0x75;
constexpr float kLsbPerG = 2048.0f;  // range ±16 g
constexpr size_t kChunk = 120;       // the Wire buffer has 128 bytes, a sample takes 6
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

bool Mpu6050::resetFifo() { return write(kUserCtrl, 0x04) && write(kUserCtrl, 0x40); }

bool Mpu6050::begin() {
    uint8_t id = 0;
    if (!read(kWhoAmI, &id, 1) || id != kAddress) return false;
    if (!write(kPwrMgmt1, 0x80)) return false;  // reset
    delay(100);
    return write(kPwrMgmt1, 0x00) &&     // internal 8 MHz oscillator
           write(kPwrMgmt2, 0x07) &&     // gyroscope is off to save power
           write(kConfig, 0x01) &&       // accelerometer bandwidth 184 Hz
           write(kSmplrtDiv, 0x01) &&    // 1 kHz / 2 = 500 Hz
           write(kAccelConfig, 0x18) &&  // ±16 g
           write(kFifoEn, 0x08) &&       // only acceleration goes to the FIFO
           resetFifo();
}

int Mpu6050::readFifo(Sample* out, int capacity) {
    uint8_t status, raw[2];
    if (!read(kIntStatus, &status, 1) || !read(kFifoCount, raw, 2)) return -1;
    const int bytes = (raw[0] << 8) | raw[1];
    if ((status & 0x10) || bytes >= 1024) {  // after an overflow sample boundaries are lost
        resetFifo();
        return -1;
    }
    int samples = min(bytes / 6, capacity);
    int done = 0;
    uint8_t buffer[kChunk];
    while (done < samples) {
        const int n = min<int>(samples - done, kChunk / 6);
        if (!read(kFifoData, buffer, n * 6)) {
            resetFifo();
            return -1;
        }
        for (int i = 0; i < n; ++i) {
            const uint8_t* p = buffer + i * 6;
            auto axis = [p](int k) { return static_cast<int16_t>((p[k] << 8) | p[k + 1]) / kLsbPerG; };
            out[done++] = Sample{axis(0), axis(2), axis(4)};
        }
    }
    return done;
}
