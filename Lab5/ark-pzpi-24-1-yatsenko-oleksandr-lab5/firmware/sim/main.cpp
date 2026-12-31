// Sensor emulator: the same core as in the firmware, but with synthetic signals.
// Prints batches to stdout, one per line; tools/send_batches.py sends them to the server.
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <random>
#include <thread>
#include <vector>

#include "tracker.h"

using namespace parcel;

struct MemStorage : IStorage {
    std::vector<uint8_t> data;
    explicit MemStorage(uint32_t capacity) : data(FlashQueue::storageSize(capacity), 0xFF) {}
    bool read(uint32_t o, void* d, size_t n) override { std::memcpy(d, &data[o], n); return true; }
    bool write(uint32_t o, const void* d, size_t n) override { std::memcpy(&data[o], d, n); return true; }
};

int main(int argc, char** argv) {
    if (argc != 5) {
        std::fprintf(stderr,
                     "sim <тривалість_с> <поріг_g> <realtime 0|1> <версія_конфігурації>\n"
                     "Сценарій у частках тривалості: 20 %% удар 8 g; 30-60 %% немає зв'язку; 40 %% удар 14 g;\n"
                     "50-80 %% перегрів до 12 °C; 65-70 %% відкрита кришка.\n");
        return 2;
    }
    const uint32_t duration = std::atoi(argv[1]);
    const bool realtime = std::atoi(argv[3]) != 0;
    if (duration < 30 || duration > 3600) return 2;
    DeviceConfig cfg;
    cfg.version = std::atoi(argv[4]);
    cfg.shockReportG = std::atof(argv[2]);
    cfg.tempPeriodS = 10;
    cfg.uploadPeriodS = 30;
    if (!cfg.valid()) return 2;

    std::random_device rd;
    std::mt19937 rng(rd());
    std::normal_distribution<float> noise(0, 0.05f);
    MemStorage es(1024), rs(4096);
    Tracker tracker(es, 1024, rs, 4096);
    const uint32_t start = static_cast<uint32_t>(std::time(nullptr));
    const auto wall = std::chrono::steady_clock::now();
    tracker.begin(Now{0, 0, start}, 1, false, rd(), cfg);

    for (uint32_t ms = 0; ms < duration * 1000; ms += 2) {  // 500 Hz
        const Now now = {ms, ms / 1000, start + ms / 1000};
        const float part = ms / (duration * 1000.0f);
        float g = 1.0f;
        const float shocks[2][2] = {{0.2f, 8.0f}, {0.4f, 14.0f}};
        for (const auto& s : shocks) {
            const float dt = ms - s[0] * duration * 1000.0f;  // half-sine lasting 12 ms
            if (dt >= 0 && dt < 12) g += (s[1] - 1.0f) * std::sin(3.14159f * dt / 12.0f);
        }
        tracker.onAccel(noise(rng), noise(rng), g + noise(rng), now);
        if (ms % 10 == 0) tracker.onLid(part >= 0.65f && part < 0.70f, now);
        if (ms % 1000 == 0) {
            tracker.onBattery(static_cast<uint16_t>(4100 - 300 * part), now);
            if (tracker.temperatureDue(now)) tracker.onTemperature(part >= 0.5f && part < 0.8f ? 12.0f : 5.0f, now);
            if (tracker.uploadDue(now)) {
                if (part >= 0.3f && part < 0.6f) {
                    tracker.onUploadFailed(now, rng());
                } else {
                    const Batch b = tracker.makeBatch(now, "sim-1.0.0");
                    uint32_t serverTime;
                    std::puts(b.json.c_str());
                    std::fflush(stdout);
                    tracker.onUploadOk(b, "{}", now, serverTime);
                }
            }
            if (realtime) std::this_thread::sleep_until(wall + std::chrono::milliseconds(ms));
        }
    }
    const Now end = {duration * 1000, duration, start + duration};
    std::puts(tracker.makeBatch(end, "sim-1.0.0").json.c_str());
    return 0;
}
