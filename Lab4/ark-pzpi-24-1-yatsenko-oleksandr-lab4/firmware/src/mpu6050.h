#pragma once
#include <Arduino.h>

// Minimal MPU6050 driver. Samples are collected in the FIFO of the chip,
// so ESP32 can sleep between reads without missing shocks.
class Mpu6050 {
public:
    struct Sample { float x, y, z; };
    static constexpr int kMaxSamples = 170;  // 1024-byte FIFO / 6 bytes per sample = 340 ms at 500 Hz

    bool begin();
    // Returns the number of samples, or -1 after a bus error or a FIFO overflow.
    int readFifo(Sample* out, int capacity);

private:
    bool write(uint8_t reg, uint8_t value);
    bool read(uint8_t reg, uint8_t* data, size_t size);
    bool resetFifo();
};
