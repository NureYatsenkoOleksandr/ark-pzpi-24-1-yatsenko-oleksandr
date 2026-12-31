// Virtual sensor for the lab 4 demo: the firmware core driven by text commands instead of real sensors.
// Buffers and settings are kept in files, so they survive a restart like the flash memory of the board.
//
// Commands (one per line, every command gets a one-line answer):
//   set key=value | apply | shock <g> | lid open|closed | temp <celsius> | battery <mV>
//   tick | upload | ok <server reply> | fail | status
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <ctime>
#include <fstream>
#include <iostream>
#include <random>
#include <string>

#include "tracker.h"

using namespace parcel;

namespace {

constexpr uint32_t kEventSlots = 1024, kReadingSlots = 4096;
const char* const kFirmware = "sim-1.0.0";

class FileStorage : public IStorage {
public:
    FileStorage(const std::string& path, uint32_t size) {
        file_.open(path, std::ios::in | std::ios::out | std::ios::binary);
        if (file_.is_open()) return;
        std::ofstream(path, std::ios::binary) << std::string(size, '\xFF');  // erased flash
        file_.open(path, std::ios::in | std::ios::out | std::ios::binary);
    }
    bool read(uint32_t offset, void* data, size_t size) override {
        file_.seekg(offset);
        return static_cast<bool>(file_.read(static_cast<char*>(data), size));
    }
    bool write(uint32_t offset, const void* data, size_t size) override {
        file_.seekp(offset);
        return static_cast<bool>(file_.write(static_cast<const char*>(data), size).flush());
    }

private:
    std::fstream file_;
};

// State that the board keeps in NVS.
struct Saved {
    unsigned boot = 0;
    bool lidOpen = false;
    DeviceConfig config;

    void load(const std::string& path) {
        std::ifstream in(path);
        unsigned low = 0;
        DeviceConfig c;
        if (in >> boot >> lidOpen >> c.version >> c.shockReportG >> c.tempPeriodS >> c.uploadPeriodS >> low) {
            c.lowBatteryPct = static_cast<uint8_t>(low);
            config = c;
        }
    }
    void save(const std::string& path) const {
        std::ofstream(path) << boot << ' ' << lidOpen << ' ' << config.version << ' ' << config.shockReportG << ' '
                            << config.tempPeriodS << ' ' << config.uploadPeriodS << ' '
                            << static_cast<unsigned>(config.lowBatteryPct);
    }
};

const auto startedAt = std::chrono::steady_clock::now();

Now now(uint32_t aheadMs = 0) {
    const auto passed = std::chrono::steady_clock::now() - startedAt;
    const uint32_t ms =
        static_cast<uint32_t>(std::chrono::duration_cast<std::chrono::milliseconds>(passed).count()) + aheadMs;
    return {ms, ms / 1000, static_cast<uint32_t>(std::time(nullptr))};
}

void answer(const std::string& text) { std::cout << text << std::endl; }

// Accelerometer samples of one hit: a half-sine lasting 12 ms and then rest.
void playShock(Tracker& tracker, float peakG, std::mt19937& rng) {
    std::normal_distribution<float> noise(0, 0.02f);
    for (uint32_t ms = 0; ms < 100; ms += 2) {  // 500 Hz
        const float hit = ms < 12 ? (peakG - 1.0f) * std::sin(3.14159f * ms / 12.0f) : 0.0f;
        tracker.onAccel(noise(rng), noise(rng), 1.0f + hit + noise(rng), now(ms));
    }
}

std::string status(const Tracker& tracker, const LinkSettings& link) {
    char buf[240];
    std::snprintf(buf, sizeof(buf),
                  "{\"battery\":%u,\"lid\":\"%s\",\"events\":%u,\"readings\":%u,\"config_version\":%u,"
                  "\"shock_report_g\":%.1f,\"ready\":%s}",
                  tracker.battery().level(), tracker.lidOpen() ? "open" : "closed",
                  static_cast<unsigned>(tracker.pendingEvents()), static_cast<unsigned>(tracker.pendingReadings()),
                  static_cast<unsigned>(tracker.config().version), tracker.config().shockReportG,
                  link.complete() ? "true" : "false");
    return buf;
}

}  // namespace

int main(int argc, char** argv) {
    if (argc != 2) {
        std::cerr << "sensor <directory for the buffer files>\n";
        return 2;
    }
    const std::string dir = argv[1], nvs = dir + "/nvs";
    FileStorage events(dir + "/ev", FlashQueue::storageSize(kEventSlots));
    FileStorage readings(dir + "/tr", FlashQueue::storageSize(kReadingSlots));
    Tracker tracker(events, kEventSlots, readings, kReadingSlots);
    Saved saved;
    saved.load(nvs);
    ++saved.boot;
    saved.save(nvs);

    std::random_device seed;
    std::mt19937 rng(seed());
    LinkSettings link;
    Batch batch;
    if (!tracker.begin(now(), static_cast<uint16_t>(saved.boot), saved.lidOpen, seed(), saved.config)) return 1;
    tracker.onBattery(4100, now());

    std::string line;
    while (std::getline(std::cin, line)) {
        const size_t space = line.find(' ');
        const std::string command = line.substr(0, space);
        const std::string value = space == std::string::npos ? "" : line.substr(space + 1);
        if (command == "set") {
            answer(link.apply(value) ? "ok" : "error");
        } else if (command == "apply") {
            answer(link.complete() ? "ok" : "error");
        } else if (command == "shock") {
            playShock(tracker, static_cast<float>(std::atof(value.c_str())), rng);
            answer(status(tracker, link));
        } else if (command == "lid") {
            tracker.onLid(value == "open", now());
            tracker.onLid(value == "open", now(60));  // longer than the contact bounce filter
            saved.lidOpen = tracker.lidOpen();
            saved.save(nvs);
            answer(status(tracker, link));
        } else if (command == "temp") {
            tracker.onTemperature(static_cast<float>(std::atof(value.c_str())), now());
            answer(status(tracker, link));
        } else if (command == "battery") {
            for (int i = 0; i < 20; ++i)  // the level is smoothed over several measurements
                tracker.onBattery(static_cast<uint16_t>(std::atoi(value.c_str())), now());
            answer(status(tracker, link));
        } else if (command == "tick" || command == "upload") {
            if (command == "tick" && !tracker.uploadDue(now())) {
                answer("wait");
                continue;
            }
            batch = tracker.makeBatch(now(), kFirmware);
            answer(batch.json);
        } else if (command == "ok") {
            uint32_t serverTime = 0;
            const bool changed = tracker.onUploadOk(batch, value, now(), serverTime);
            if (changed) {
                saved.config = tracker.config();
                saved.save(nvs);
            }
            answer(changed ? "new config" : "ok");
        } else if (command == "fail") {
            tracker.onUploadFailed(now(), rng());
            answer("ok");
        } else if (command == "status") {
            answer(status(tracker, link));
        } else {
            answer("error");
        }
    }
    return 0;
}
