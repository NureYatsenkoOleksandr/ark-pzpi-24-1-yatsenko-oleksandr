#pragma once
#include <Arduino.h>

#include <functional>
#include <string>

// BLE service for a phone: status, settings, commands. Requires pairing with a PIN.
class BleService {
public:
    // onSetting returns false for an invalid line; onCommand runs a command.
    void begin(const std::string& name, uint32_t pin, std::function<bool(const std::string&)> onSetting,
               std::function<bool(const std::string&)> onCommand);
    void end();
    void notifyStatus(const std::string& json);
    bool running() const { return running_; }
    bool connected() const;

private:
    bool running_ = false;
};
