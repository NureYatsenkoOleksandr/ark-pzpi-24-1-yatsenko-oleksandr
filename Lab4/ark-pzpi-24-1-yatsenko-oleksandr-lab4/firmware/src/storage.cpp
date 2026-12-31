#include "storage.h"

#include <LittleFS.h>

bool SegmentedFile::read(uint32_t offset, void* data, size_t size) {
    uint8_t* out = static_cast<uint8_t*>(data);
    while (size) {
        const uint32_t inside = offset % kSegment;
        const size_t part = min<size_t>(size, kSegment - inside);
        const uint32_t segment = offset / kSegment;
        if (!reader_ || segment != readSegment_) {
            const String name = path(segment);
            if (!LittleFS.exists(name)) return false;
            reader_ = LittleFS.open(name, "r");
            readSegment_ = segment;
        }
        if (!reader_ || !reader_.seek(inside) || reader_.read(out, part) != part) return false;
        out += part; offset += part; size -= part;
    }
    return true;
}

bool SegmentedFile::write(uint32_t offset, const void* data, size_t size) {
    const uint8_t* in = static_cast<const uint8_t*>(data);
    reader_ = File();  // an open reader would not see the new data
    while (size) {
        const uint32_t inside = offset % kSegment;
        const size_t part = min<size_t>(size, kSegment - inside);
        const String name = path(offset / kSegment);
        if (!LittleFS.exists(name)) {
            File created = LittleFS.open(name, "w");
            static const uint8_t zeros[256] = {};
            for (uint32_t i = 0; i < kSegment; i += sizeof(zeros))
                if (created.write(zeros, sizeof(zeros)) != sizeof(zeros)) return false;
        }
        File f = LittleFS.open(name, "r+");
        if (!f || !f.seek(inside) || f.write(in, part) != part) return false;
        f.close();
        in += part; offset += part; size -= part;
    }
    return true;
}

uint16_t SettingsStore::nextBoot() {
    const uint16_t boot = prefs_.getUShort("boot", 0) + 1;
    prefs_.putUShort("boot", boot);
    return boot;
}

parcel::LinkSettings SettingsStore::loadLink() {
    parcel::LinkSettings s;
    s.wifiSsid = prefs_.getString("ssid", "").c_str();
    s.wifiPass = prefs_.getString("pass", "").c_str();
    s.apiUrl = prefs_.getString("url", "").c_str();
    s.serial = prefs_.getString("serial", "").c_str();
    s.deviceKey = prefs_.getString("key", "").c_str();
    return s;
}

void SettingsStore::saveLink(const parcel::LinkSettings& s) {
    prefs_.putString("ssid", s.wifiSsid.c_str());
    prefs_.putString("pass", s.wifiPass.c_str());
    prefs_.putString("url", s.apiUrl.c_str());
    prefs_.putString("serial", s.serial.c_str());
    prefs_.putString("key", s.deviceKey.c_str());
}

parcel::DeviceConfig SettingsStore::loadConfig() {
    parcel::DeviceConfig c;
    c.version = prefs_.getUInt("ver", 0);
    c.shockReportG = prefs_.getFloat("shock", c.shockReportG);
    c.tempPeriodS = prefs_.getUInt("tper", c.tempPeriodS);
    c.uploadPeriodS = prefs_.getUInt("uper", c.uploadPeriodS);
    c.lowBatteryPct = prefs_.getUChar("low", c.lowBatteryPct);
    return c;
}

void SettingsStore::saveConfig(const parcel::DeviceConfig& c) {
    prefs_.putUInt("ver", c.version);
    prefs_.putFloat("shock", c.shockReportG);
    prefs_.putUInt("tper", c.tempPeriodS);
    prefs_.putUInt("uper", c.uploadPeriodS);
    prefs_.putUChar("low", c.lowBatteryPct);
}

uint32_t SettingsStore::blePin() {
    uint32_t pin = prefs_.getUInt("pin", 0);
    if (pin < 100000 || pin > 999999) {
        pin = 100000 + esp_random() % 900000;
        prefs_.putUInt("pin", pin);
    }
    return pin;
}

void SettingsStore::factoryReset() {
    const uint16_t boot = prefs_.getUShort("boot", 0);
    const bool lid = lidOpen();
    prefs_.clear();
    prefs_.putUShort("boot", boot);
    saveLid(lid);
}
