#pragma once
#include <cstdint>
#include <string>

namespace parcel {

// Operating parameters sent by the server.
struct DeviceConfig {
    uint32_t version = 0;
    float shockReportG = 3.0f;
    uint32_t tempPeriodS = 300;
    uint32_t uploadPeriodS = 900;
    uint8_t lowBatteryPct = 20;

    bool valid() const;
    bool operator==(const DeviceConfig& o) const {
        return version == o.version && shockReportG == o.shockReportG && tempPeriodS == o.tempPeriodS &&
               uploadPeriodS == o.uploadPeriodS && lowBatteryPct == o.lowBatteryPct;
    }
};

// Connection parameters written by a phone over BLE.
struct LinkSettings {
    std::string wifiSsid, wifiPass, apiUrl, serial, deviceKey;

    bool complete() const { return !wifiSsid.empty() && !apiUrl.empty() && !serial.empty() && !deviceKey.empty(); }
    // Parses a "key=value" line. Returns false and changes nothing if the line is invalid.
    bool apply(const std::string& line);
};

}  // namespace parcel
