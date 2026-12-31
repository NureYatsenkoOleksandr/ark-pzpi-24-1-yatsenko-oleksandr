#pragma once
#include <Arduino.h>

// A single DS18B20 on a 1-Wire bus. A conversion takes up to 750 ms and does not block the program.
class Ds18b20 {
public:
    explicit Ds18b20(int pin) : pin_(pin) {}
    void begin() { pinMode(pin_, OUTPUT_OPEN_DRAIN); digitalWrite(pin_, HIGH); }
    bool startConversion();
    bool readCelsius(float& out);  // call at least 750 ms after startConversion

private:
    bool reset();
    void writeByte(uint8_t value);
    uint8_t readByte();
    int pin_;
};
