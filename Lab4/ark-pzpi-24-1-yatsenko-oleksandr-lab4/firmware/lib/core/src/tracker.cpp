#include "tracker.h"

#include <cmath>
#include <cstdio>
#include <cstdlib>

namespace parcel {

namespace {

const char* kindName(Kind kind) {
    switch (kind) {
        case Kind::Shock: return "shock";
        case Kind::Open: return "open";
        case Kind::Close: return "close";
        case Kind::LowBattery: return "low_battery";
        default: return "boot";
    }
}

int16_t centi(float value) {
    const float scaled = std::round(value * 100.0f);
    return static_cast<int16_t>(scaled > 32767 ? 32767 : scaled < -32768 ? -32768 : scaled);
}

}  // namespace

bool jsonNumber(const std::string& json, const char* key, double& out) {
    const std::string needle = std::string("\"") + key + "\":";
    const size_t at = json.find(needle);
    if (at == std::string::npos) return false;
    const char* begin = json.c_str() + at + needle.size();
    char* end = nullptr;
    out = std::strtod(begin, &end);
    return end != begin && std::isfinite(out);
}

bool Tracker::begin(const Now& now, uint16_t boot, bool lidWasOpen, uint32_t randomId, const DeviceConfig& config) {
    boot_ = boot;
    lid_ = LidDebouncer(lidWasOpen);
    if (config.valid()) config_ = config;
    shock_.setThreshold(config_.shockReportG);
    bool newEvents = false, newReadings = false;
    storageOk_ = events_.open(newEvents) && readings_.open(newReadings);
    if (storageOk_ && (newEvents || newReadings || events_.logId() == 0 || events_.logId() != readings_.logId())) {
        // Numbering has started again, so the server needs a new buffer identifier.
        const uint32_t id = randomId ? randomId : 1;
        storageOk_ = events_.setLogId(id) && readings_.setLogId(id);
    }
    store(events_, Kind::Boot, 0, 0, now);
    return storageOk_;
}

void Tracker::store(FlashQueue& queue, Kind kind, float value, uint16_t durationMs, const Now& now) {
    Record r = {};
    r.ts = now.unixS;
    r.uptimeS = now.uptimeS;
    r.boot = boot_;
    r.kind = kind;
    r.value = centi(value);
    r.durationMs = durationMs;
    storageOk_ = queue.push(r);
}

void Tracker::onAccel(float ax, float ay, float az, const Now& now) {
    Shock s;
    if (shock_.feed(ax, ay, az, s)) store(events_, Kind::Shock, s.peakG, s.durationMs, now);
}

void Tracker::onLid(bool open, const Now& now) {
    if (lid_.feed(open, now.uptimeMs)) store(events_, lid_.isOpen() ? Kind::Open : Kind::Close, 0, 0, now);
}

void Tracker::onTemperature(float celsius, const Now& now) {
    lastTempS_ = now.uptimeS;
    haveTemp_ = true;
    if (celsius >= -55.0f && celsius <= 125.0f) store(readings_, Kind::Temperature, celsius, 0, now);
}

void Tracker::onBattery(uint16_t millivolts, const Now& now) {
    if (battery_.feed(millivolts, config_.lowBatteryPct))
        store(events_, Kind::LowBattery, battery_.level(), 0, now);
}

bool Tracker::temperatureDue(const Now& now) const {
    const uint32_t period = config_.tempPeriodS * (battery_.saving() ? 2 : 1);
    return !haveTemp_ || now.uptimeS - lastTempS_ >= period;
}

bool Tracker::uploadDue(const Now& now) const {
    if (failures_ && static_cast<int32_t>(now.uptimeS - retryAtS_) < 0) return false;
    if (!uploaded_ || events_.size() > 0) return true;  // events are urgent, temperature waits for the schedule
    const uint32_t period = config_.uploadPeriodS * (battery_.saving() ? 4 : 1);
    return now.uptimeS - lastUploadS_ >= period;
}

uint32_t Tracker::resolveTime(const Record& r, const Now& now) const {
    if (r.ts || !now.unixS || r.boot != boot_) return r.ts;
    return now.unixS - (now.uptimeS - r.uptimeS);  // the clock was synchronised after the event
}

Batch Tracker::makeBatch(const Now& now, const char* firmware) const {
    Batch batch;
    char buf[160];
    std::snprintf(buf, sizeof(buf), "{\"log_id\":%u,\"firmware\":\"%s\",\"config_version\":%u,\"battery_pct\":%u,",
                  static_cast<unsigned>(events_.logId()), firmware, static_cast<unsigned>(config_.version),
                  battery_.level());
    batch.json.reserve(8192);
    batch.json = buf;

    const FlashQueue* queues[] = {&events_, &readings_};
    const char* names[] = {"\"events\":[", "],\"readings\":["};
    const uint32_t limits[] = {kMaxEvents, kMaxReadings};
    uint32_t* last[] = {&batch.lastEventSeq, &batch.lastReadingSeq};
    for (int q = 0; q < 2; ++q) {
        batch.json += names[q];
        const uint32_t count = queues[q]->size() < limits[q] ? queues[q]->size() : limits[q];
        bool first = true;
        for (uint32_t i = 0; i < count; ++i) {
            // A damaged record is skipped but still acknowledged; otherwise the queue would stop.
            *last[q] = queues[q]->seqAt(i);
            Record r;
            if (!queues[q]->peek(i, r)) continue;
            char ts[12] = "null";
            const uint32_t t = resolveTime(r, now);
            if (t) std::snprintf(ts, sizeof(ts), "%u", static_cast<unsigned>(t));
            if (r.kind == Kind::Temperature)
                std::snprintf(buf, sizeof(buf), "%s{\"seq\":%u,\"ts\":%s,\"celsius\":%.2f}", first ? "" : ",",
                              static_cast<unsigned>(r.seq), ts, r.value / 100.0);
            else if (r.kind == Kind::Shock)
                std::snprintf(buf, sizeof(buf),
                              "%s{\"seq\":%u,\"kind\":\"shock\",\"ts\":%s,\"peak_g\":%.2f,\"duration_ms\":%u}",
                              first ? "" : ",", static_cast<unsigned>(r.seq), ts, r.value / 100.0, r.durationMs);
            else
                std::snprintf(buf, sizeof(buf), "%s{\"seq\":%u,\"kind\":\"%s\",\"ts\":%s}", first ? "" : ",",
                              static_cast<unsigned>(r.seq), kindName(r.kind), ts);
            batch.json += buf;
            first = false;
        }
    }
    batch.json += "]}";
    return batch;
}

bool Tracker::onUploadOk(const Batch& batch, const std::string& response, const Now& now, uint32_t& serverTime) {
    if (batch.lastEventSeq) storageOk_ = events_.ack(batch.lastEventSeq);
    if (batch.lastReadingSeq) storageOk_ = readings_.ack(batch.lastReadingSeq) && storageOk_;
    failures_ = 0;
    uploaded_ = true;
    lastUploadS_ = now.uptimeS;

    double v = 0;
    serverTime = jsonNumber(response, "server_time", v) && v > 0 ? static_cast<uint32_t>(v) : 0;
    double version, shock, temp, upload, low;
    if (!jsonNumber(response, "version", version) || !jsonNumber(response, "shock_report_g", shock) ||
        !jsonNumber(response, "temp_period_s", temp) || !jsonNumber(response, "upload_period_s", upload) ||
        !jsonNumber(response, "low_battery_pct", low))
        return false;
    if (version < 1 || version > 4294967295.0 || temp < 0 || temp > 1e6 || upload < 0 || upload > 1e6 || low < 0 ||
        low > 100)
        return false;
    DeviceConfig next;
    next.version = static_cast<uint32_t>(version);
    next.shockReportG = static_cast<float>(shock);
    next.tempPeriodS = static_cast<uint32_t>(temp);
    next.uploadPeriodS = static_cast<uint32_t>(upload);
    next.lowBatteryPct = static_cast<uint8_t>(low);
    if (!next.valid() || next == config_) return false;
    config_ = next;
    shock_.setThreshold(config_.shockReportG);
    return true;
}

void Tracker::onUploadFailed(const Now& now, uint32_t random) {
    // Exponential pause of 10-640 s with a random part, so that devices do not retry together.
    const uint32_t delay = 10u << (failures_ < 6 ? failures_ : 6);
    if (failures_ < 255) ++failures_;
    retryAtS_ = now.uptimeS + delay + random % (delay / 2);
}

}  // namespace parcel
