#include "sensors.h"

#include <cmath>

namespace parcel {

bool ShockDetector::feed(float ax, float ay, float az, Shock& out) {
    const float g = std::sqrt(ax * ax + ay * ay + az * az);
    if (!active_) {
        if (g < threshold_) return false;
        active_ = true;
        peak_ = g;
        elapsedMs_ = quietMs_ = 0;
        return false;
    }
    elapsedMs_ += msPerSample_;
    if (g > peak_) peak_ = g;
    quietMs_ = g >= threshold_ * kReleaseRatio ? 0 : quietMs_ + msPerSample_;
    if (quietMs_ < kQuietMs && elapsedMs_ < kMaxMs) return false;
    active_ = false;
    out.peakG = peak_;
    out.durationMs = static_cast<uint16_t>(elapsedMs_ - quietMs_ + msPerSample_);
    return true;
}

bool LidDebouncer::feed(bool open, uint32_t nowMs) {
    if (open != last_) {
        last_ = open;
        changedAt_ = nowMs;
    }
    if (last_ == stable_ || nowMs - changedAt_ < holdMs_) return false;
    stable_ = last_;
    return true;
}

uint8_t BatteryMonitor::percent(uint16_t mv) {
    // Approximate Li-ion discharge curve without load, linear between the points.
    static const uint16_t kMv[] = {3300, 3600, 3700, 3750, 3800, 3900, 4000, 4100, 4200};
    static const uint8_t kPct[] = {0, 10, 25, 40, 55, 70, 82, 92, 100};
    const int n = sizeof(kPct);
    if (mv <= kMv[0]) return 0;
    for (int i = 1; i < n; ++i)
        if (mv < kMv[i]) return kPct[i - 1] + (mv - kMv[i - 1]) * (kPct[i] - kPct[i - 1]) / (kMv[i] - kMv[i - 1]);
    return 100;
}

bool BatteryMonitor::feed(uint16_t millivolts, uint8_t lowPct) {
    const uint8_t now = percent(millivolts);
    level_ = first_ ? now : static_cast<uint8_t>((level_ * 3 + now + 2) / 4);  // smoothing
    first_ = false;
    if (level_ > lowPct + kRearm) reported_ = false;
    if (reported_ || level_ > lowPct) return false;
    reported_ = true;
    return true;
}

}  // namespace parcel
