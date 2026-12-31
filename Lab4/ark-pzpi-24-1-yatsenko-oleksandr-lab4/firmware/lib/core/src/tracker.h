#pragma once
#include <string>

#include "flash_queue.h"
#include "sensors.h"
#include "device_settings.h"

namespace parcel {

struct Now {
    uint32_t uptimeMs;
    uint32_t uptimeS;
    uint32_t unixS;  // 0 if the time is unknown
};

struct Batch {
    std::string json;
    uint32_t lastEventSeq = 0, lastReadingSeq = 0;
};

// Business logic of the device. It does not depend on Arduino, so it is tested on a computer.
class Tracker {
public:
    static constexpr float kSampleHz = 500.0f;
    static constexpr uint32_t kMaxEvents = 40, kMaxReadings = 60;

    Tracker(IStorage& events, uint32_t eventCapacity, IStorage& readings, uint32_t readingCapacity)
        : events_(events, eventCapacity), readings_(readings, readingCapacity), shock_(kSampleHz), lid_(false) {}

    // lidWasOpen is the lid state before power-off: opening without power is recorded too.
    bool begin(const Now& now, uint16_t boot, bool lidWasOpen, uint32_t randomId, const DeviceConfig& config);

    void onAccel(float ax, float ay, float az, const Now& now);
    void onLid(bool open, const Now& now);
    void onTemperature(float celsius, const Now& now);
    void onBattery(uint16_t millivolts, const Now& now);

    bool temperatureDue(const Now& now) const;
    bool uploadDue(const Now& now) const;
    Batch makeBatch(const Now& now, const char* firmware) const;
    // Returns true if the server has sent a new valid configuration.
    bool onUploadOk(const Batch& batch, const std::string& response, const Now& now, uint32_t& serverTime);
    void onUploadFailed(const Now& now, uint32_t random);

    const DeviceConfig& config() const { return config_; }
    const BatteryMonitor& battery() const { return battery_; }
    bool lidOpen() const { return lid_.isOpen(); }
    bool busy() const { return shock_.active() || lid_.settling(); }  // do not sleep in the middle of an event
    uint32_t pendingEvents() const { return events_.size(); }
    uint32_t pendingReadings() const { return readings_.size(); }
    uint32_t dropped() const { return events_.dropped() + readings_.dropped(); }
    bool storageOk() const { return storageOk_; }

private:
    void store(FlashQueue& queue, Kind kind, float value, uint16_t durationMs, const Now& now);
    uint32_t resolveTime(const Record& record, const Now& now) const;

    FlashQueue events_, readings_;
    ShockDetector shock_;
    LidDebouncer lid_;
    BatteryMonitor battery_;
    DeviceConfig config_;
    uint16_t boot_ = 0;
    uint32_t lastTempS_ = 0, lastUploadS_ = 0, retryAtS_ = 0;
    uint8_t failures_ = 0;
    bool haveTemp_ = false, uploaded_ = false, storageOk_ = true;
};

// Reads a number by key from the compact JSON reply of our own server.
bool jsonNumber(const std::string& json, const char* key, double& out);

}  // namespace parcel
