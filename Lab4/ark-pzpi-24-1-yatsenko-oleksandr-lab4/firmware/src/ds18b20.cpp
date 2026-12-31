#include "ds18b20.h"

static portMUX_TYPE busMux = portMUX_INITIALIZER_UNLOCKED;

bool Ds18b20::reset() {
    digitalWrite(pin_, LOW);
    delayMicroseconds(480);
    portENTER_CRITICAL(&busMux);
    digitalWrite(pin_, HIGH);
    delayMicroseconds(70);
    const bool present = digitalRead(pin_) == LOW;
    portEXIT_CRITICAL(&busMux);
    delayMicroseconds(410);
    return present;
}

void Ds18b20::writeByte(uint8_t value) {
    for (int i = 0; i < 8; ++i, value >>= 1) {
        portENTER_CRITICAL(&busMux);  // interrupts must not stretch the time slots
        digitalWrite(pin_, LOW);
        delayMicroseconds((value & 1) ? 6 : 60);
        digitalWrite(pin_, HIGH);
        portEXIT_CRITICAL(&busMux);
        delayMicroseconds((value & 1) ? 64 : 10);
    }
}

uint8_t Ds18b20::readByte() {
    uint8_t value = 0;
    for (int i = 0; i < 8; ++i) {
        portENTER_CRITICAL(&busMux);
        digitalWrite(pin_, LOW);
        delayMicroseconds(3);
        digitalWrite(pin_, HIGH);
        delayMicroseconds(9);
        if (digitalRead(pin_)) value |= 1 << i;
        portEXIT_CRITICAL(&busMux);
        delayMicroseconds(55);
    }
    return value;
}

bool Ds18b20::startConversion() {
    if (!reset()) return false;
    writeByte(0xCC);  // SKIP ROM: there is only one sensor
    writeByte(0x44);  // CONVERT T
    return true;
}

bool Ds18b20::readCelsius(float& out) {
    if (!reset()) return false;
    writeByte(0xCC);
    writeByte(0xBE);  // READ SCRATCHPAD
    uint8_t d[9], crc = 0, any = 0;
    for (uint8_t& b : d) b = readByte();
    for (int i = 0; i < 9; ++i) {
        any |= d[i];
        uint8_t b = d[i];
        for (int k = 0; k < 8; ++k, b >>= 1) {
            const uint8_t mix = (crc ^ b) & 1;
            crc >>= 1;
            if (mix) crc ^= 0x8C;
        }
    }
    if (crc != 0 || any == 0) return false;  // all zeros have a valid CRC but mean a shorted bus
    out = static_cast<int16_t>((d[1] << 8) | d[0]) / 16.0f;
    return out != 85.0f;  // 85 °C is the power-on value: no conversion has been done
}
