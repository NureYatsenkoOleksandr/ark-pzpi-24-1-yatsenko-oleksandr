#pragma once
#include <cstdint>

namespace parcel {

struct Shock {
    float peakG;
    uint16_t durationMs;
};

// Finds shocks in the acceleration stream. The vector length does not depend on box orientation (1 g at rest).
class ShockDetector {
public:
    explicit ShockDetector(float sampleHz) : msPerSample_(1000.0f / sampleHz) {}
    void setThreshold(float g) { threshold_ = g; }
    // Returns true when a shock has ended and fills out.
    bool feed(float ax, float ay, float az, Shock& out);
    bool active() const { return active_; }

private:
    static constexpr float kReleaseRatio = 0.6f;  // hysteresis: ringing does not split a shock
    static constexpr float kQuietMs = 20.0f;
    static constexpr float kMaxMs = 1000.0f;
    float msPerSample_;
    float threshold_ = 3.0f;
    float peak_ = 0, elapsedMs_ = 0, quietMs_ = 0;
    bool active_ = false;
};

// Removes contact bounce of the reed switch.
class LidDebouncer {
public:
    LidDebouncer(bool open, uint32_t holdMs = 50) : stable_(open), last_(open), holdMs_(holdMs) {}
    // Returns true when the stable state has changed.
    bool feed(bool open, uint32_t nowMs);
    bool isOpen() const { return stable_; }
    bool settling() const { return last_ != stable_; }

private:
    bool stable_, last_;
    uint32_t holdMs_, changedAt_ = 0;
};

// Estimates the charge of one Li-ion cell by voltage and warns with hysteresis.
class BatteryMonitor {
public:
    static uint8_t percent(uint16_t millivolts);
    // Returns true once when the charge drops to the limit.
    bool feed(uint16_t millivolts, uint8_t lowPct);
    uint8_t level() const { return level_; }
    bool saving() const { return level_ <= 10; }  // economy mode

private:
    static constexpr uint8_t kRearm = 10;
    uint8_t level_ = 100;
    bool first_ = true, reported_ = false;
};

}  // namespace parcel
