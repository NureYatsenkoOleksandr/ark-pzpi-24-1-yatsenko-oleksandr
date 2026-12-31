// Wokwi has no Bluetooth, so the service channel works over the serial port.
// The same settings and commands are accepted; several of them are separated with ";".
#include "ble_service.h"

namespace {
std::function<bool(const std::string&)> applySetting, runCommand;

void handle(const std::string& item) {
    const size_t eq = item.find('=');
    const bool ok = eq == std::string::npos ? runCommand(item) : applySetting(item);
    Serial.printf("%s -> %s\n", item.substr(0, eq).c_str(), ok ? "ok" : "error");
}

void readLines(void*) {
    std::string item;
    for (;;) {
        while (Serial.available()) {
            const char c = static_cast<char>(Serial.read());
            if (c != ';' && c != '\n' && c != '\r') {
                item += c;
            } else if (!item.empty()) {
                handle(item);
                item.clear();
            }
        }
        vTaskDelay(pdMS_TO_TICKS(20));
    }
}
}  // namespace

bool BleService::connected() const { return true; }  // the service window does not close

void BleService::begin(const std::string&, uint32_t, std::function<bool(const std::string&)> onSetting,
                       std::function<bool(const std::string&)> onCommand) {
    applySetting = onSetting;
    runCommand = onCommand;
    xTaskCreate(readLines, "service", 4096, nullptr, 1, nullptr);
    running_ = true;
}

void BleService::notifyStatus(const std::string& json) {
    static std::string shown;
    if (json == shown) return;
    shown = json;
    Serial.println(json.c_str());
}

void BleService::end() { running_ = false; }
