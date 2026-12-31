#pragma once
#include <cstdint>

// Wiring (ESP32 DevKit). The battery divider is 100k / 100k, so the voltage is multiplied by 2.
namespace board {
constexpr int kSda = 21, kScl = 22;      // MPU6050
constexpr int kOneWire = 4;              // DS18B20, 4.7k pull-up to 3.3 V
constexpr int kReed = 27;                // reed switch to GND: LOW when the lid is closed
constexpr int kButton = 0;               // BOOT button: BLE service mode
constexpr int kBattery = 34;             // ADC1, because ADC2 is unavailable while Wi-Fi is on
constexpr float kBatteryDivider = 2.0f;
constexpr char kFirmware[] = "1.0.0";
}  // namespace board
