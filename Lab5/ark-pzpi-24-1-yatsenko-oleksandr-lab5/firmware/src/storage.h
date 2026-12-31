#pragma once
#include <Arduino.h>
#include <LittleFS.h>
#include <Preferences.h>

#include "flash_queue.h"
#include "device_settings.h"

// Queue in LittleFS split into files smaller than a flash block (4 KB),
// so that changing one record does not rewrite the whole buffer.
class SegmentedFile : public parcel::IStorage {
public:
    explicit SegmentedFile(const char* prefix) : prefix_(prefix) {}
    bool read(uint32_t offset, void* data, size_t size) override;
    bool write(uint32_t offset, const void* data, size_t size) override;

private:
    static constexpr uint32_t kSegment = 3072;
    String path(uint32_t segment) const { return String("/") + prefix_ + "_" + String(segment); }
    const char* prefix_;
    File reader_;  // stays open between reads: the whole queue is scanned at startup
    uint32_t readSegment_ = 0;
};

// Settings in non-volatile storage (NVS).
class SettingsStore {
public:
    bool begin() { return prefs_.begin("parcelpass", false); }
    uint16_t nextBoot();
    parcel::LinkSettings loadLink();
    void saveLink(const parcel::LinkSettings& link);
    parcel::DeviceConfig loadConfig();
    void saveConfig(const parcel::DeviceConfig& config);
    bool lidOpen() { return prefs_.getBool("lid", false); }
    void saveLid(bool open) { prefs_.putBool("lid", open); }
    uint32_t blePin();
    void factoryReset();  // the event buffer is kept because it is evidence

private:
    Preferences prefs_;
};
