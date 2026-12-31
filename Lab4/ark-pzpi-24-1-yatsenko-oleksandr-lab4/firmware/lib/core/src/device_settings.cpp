#include "device_settings.h"

namespace parcel {

bool DeviceConfig::valid() const {
    return version > 0 && shockReportG >= 1.5f && shockReportG <= 16.0f && tempPeriodS >= 10 && tempPeriodS <= 3600 &&
           uploadPeriodS >= 30 && uploadPeriodS <= 86400 && lowBatteryPct >= 5 && lowBatteryPct <= 50;
}

bool LinkSettings::apply(const std::string& line) {
    const size_t eq = line.find('=');
    if (eq == std::string::npos) return false;
    const std::string key = line.substr(0, eq), value = line.substr(eq + 1);
    for (char c : value)
        if (static_cast<unsigned char>(c) < 0x20) return false;  // control characters would break an HTTP header

    if (key == "wifi_ssid" && !value.empty() && value.size() <= 32) wifiSsid = value;
    else if (key == "wifi_pass" && (value.empty() || (value.size() >= 8 && value.size() <= 63))) wifiPass = value;
    else if (key == "api_url" && value.compare(0, 8, "https://") == 0 && value.size() > 8 && value.size() <= 120 &&
             value[value.size() - 1] != '/') apiUrl = value;
    else if (key == "serial" && value.size() >= 4 && value.size() <= 32) serial = value;
    else if (key == "device_key" && value.size() >= 32 && value.size() <= 64) deviceKey = value;
    else return false;
    return true;
}

}  // namespace parcel
