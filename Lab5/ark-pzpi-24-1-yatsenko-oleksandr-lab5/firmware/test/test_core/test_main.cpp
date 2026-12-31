// Core tests on a computer: cmake -B build && cmake --build build && ctest --test-dir build
#include <cmath>
#include <cstdio>
#include <cstring>
#include <vector>

#include "tracker.h"

using namespace parcel;

static int failed = 0, checks = 0;
#define CHECK(cond) \
    do { ++checks; if (!(cond)) { ++failed; std::printf("%s:%d: %s\n", __FILE__, __LINE__, #cond); } } while (0)

struct MemStorage : IStorage {
    std::vector<uint8_t> data;
    bool failWrites = false;
    explicit MemStorage(uint32_t capacity) : data(FlashQueue::storageSize(capacity), 0xFF) {}
    bool read(uint32_t o, void* d, size_t n) override { std::memcpy(d, &data[o], n); return true; }
    bool write(uint32_t o, const void* d, size_t n) override {
        if (failWrites) return false;
        std::memcpy(&data[o], d, n);
        return true;
    }
};

static Record rec(int16_t value) { Record r = {}; r.kind = Kind::Shock; r.value = value; return r; }
static Now at(uint32_t s, uint32_t unixS = 0) { return Now{s * 1000, s, unixS}; }

static void testShock() {
    ShockDetector d(500);
    d.setThreshold(4);
    Shock s;
    int count = 0;
    auto feed = [&](float g, int n) { while (n--) count += d.feed(0, 0, g, s); };
    feed(1, 100); feed(3.9f, 10);
    CHECK(count == 0);
    feed(6, 3); feed(9, 2); feed(1, 5); feed(5, 2); feed(1, 20);  // ringing within one shock
    CHECK(count == 1 && std::fabs(s.peakG - 9) < 0.01f);
    CHECK(s.durationMs >= 22 && s.durationMs <= 26);
    feed(8, 600);
    CHECK(count == 2);  // a long signal does not block the detector
}

static void testLid() {
    LidDebouncer d(false);
    CHECK(!d.feed(true, 0) && !d.feed(false, 10) && !d.feed(true, 20));
    CHECK(!d.feed(true, 60) && d.feed(true, 70) && d.isOpen());
    CHECK(!d.feed(true, 500));
}

static void testBattery() {
    CHECK(BatteryMonitor::percent(3000) == 0 && BatteryMonitor::percent(4300) == 100);
    for (uint16_t mv = 3301; mv < 4250; ++mv) CHECK(BatteryMonitor::percent(mv) >= BatteryMonitor::percent(mv - 1));
    BatteryMonitor b;
    CHECK(!b.feed(4000, 20) && b.level() == 82);
    int alarms = 0;
    for (int i = 0; i < 50; ++i) alarms += b.feed(i % 2 ? 3600 : 3620, 20);
    CHECK(alarms == 1 && b.level() <= 13);
}

static void testQueue() {
    MemStorage m(4);
    bool formatted = false;
    {
        FlashQueue q(m, 4);
        CHECK(q.open(formatted) && formatted && q.setLogId(77));
        for (int i = 1; i <= 3; ++i) { Record r = rec(i); CHECK(q.push(r)); }
        CHECK(q.ack(1) && q.size() == 2 && !q.ack(9));
    }
    FlashQueue q(m, 4);  // restart
    Record r;
    CHECK(q.open(formatted) && !formatted && q.logId() == 77 && q.size() == 2);
    CHECK(q.peek(0, r) && r.value == 2 && r.seq == 2);
    for (int i = 4; i <= 8; ++i) { Record n = rec(i); q.push(n); }
    CHECK(q.size() == 4 && q.dropped() == 3 && q.peek(0, r) && r.value == 5);
    CHECK(q.ack(8) && q.size() == 0 && !q.peek(0, r));
    FlashQueue empty(m, 4);  // numbering continues after everything is confirmed
    empty.open(formatted);
    Record next = rec(9);
    CHECK(empty.size() == 0 && empty.push(next) && next.seq == 9);
}

static void testQueueDamage() {
    MemStorage m(4);
    bool formatted;
    FlashQueue q(m, 4);
    q.open(formatted);
    for (int i = 1; i <= 3; ++i) { Record r = rec(i); q.push(r); }
    m.data[32 + 24 + 16] ^= 1;  // the second record is damaged
    Record r;
    CHECK(q.peek(0, r) && !q.peek(1, r) && q.peek(2, r));
    q.ack(1);
    m.data[(2 % 2) * 16] ^= 1;  // the newest header is damaged: the previous one is used
    FlashQueue again(m, 4);
    CHECK(again.open(formatted) && !formatted && again.size() == 3);
}

struct Rig {
    MemStorage e{16}, t{16};
    Tracker tr{e, 16, t, 16};
};

static void testTrackerFlow() {
    Rig g;
    CHECK(g.tr.begin(at(0), 1, false, 1234, DeviceConfig()));
    CHECK(g.tr.uploadDue(at(1)));
    g.tr.onBattery(4200, at(1));
    g.tr.onTemperature(5.25f, at(10));
    for (int i = 0; i < 5; ++i) g.tr.onAccel(0, 0, 7, at(12));
    for (int i = 0; i < 20; ++i) g.tr.onAccel(0, 0, 1, at(12));
    Batch b = g.tr.makeBatch(at(100, 1700000100), "1.0.0");  // the time becomes known only at second 100
    CHECK(b.json == "{\"log_id\":1234,\"firmware\":\"1.0.0\",\"config_version\":0,\"battery_pct\":100,\"events\":["
                    "{\"seq\":1,\"kind\":\"boot\",\"ts\":1700000000},"
                    "{\"seq\":2,\"kind\":\"shock\",\"ts\":1700000012,\"peak_g\":7.00,\"duration_ms\":10}],"
                    "\"readings\":[{\"seq\":1,\"ts\":1700000010,\"celsius\":5.25}]}");

    for (int i = 0; i < 5; ++i) g.tr.onAccel(9, 0, 0, at(101));  // a shock while the batch is being sent
    for (int i = 0; i < 20; ++i) g.tr.onAccel(1, 0, 0, at(101));
    uint32_t serverTime = 0;
    const char* reply = "{\"accepted\":3,\"duplicates\":0,\"server_time\":1700000101,\"config\":{\"version\":2,"
                        "\"shock_report_g\":3.5,\"temp_period_s\":60,\"upload_period_s\":600,\"low_battery_pct\":15}}";
    CHECK(g.tr.onUploadOk(b, reply, at(101), serverTime) && serverTime == 1700000101);
    CHECK(g.tr.config().version == 2 && g.tr.config().tempPeriodS == 60);
    CHECK(g.tr.pendingEvents() == 1 && g.tr.pendingReadings() == 0);  // the new shock is not lost
}

static void testRebootWithoutClock() {
    MemStorage e(16), t(16);
    { Tracker a(e, 16, t, 16); a.begin(at(0), 1, false, 5, DeviceConfig()); }
    Tracker b(e, 16, t, 16);
    b.begin(at(0), 2, false, 6, DeviceConfig());
    const std::string json = b.makeBatch(at(50, 1700000050), "1").json;
    CHECK(json.find("\"log_id\":5,") != std::string::npos);
    CHECK(json.find("{\"seq\":1,\"kind\":\"boot\",\"ts\":null}") != std::string::npos);
    CHECK(json.find("{\"seq\":2,\"kind\":\"boot\",\"ts\":1700000000}") != std::string::npos);
}

static void testLidOpenedWhileOff() {
    Rig g;
    g.tr.begin(at(0), 2, false, 5, DeviceConfig());
    for (uint32_t ms = 0; ms <= 100; ms += 10) g.tr.onLid(true, Now{ms, 0, 0});
    CHECK(g.tr.lidOpen() && g.tr.pendingEvents() == 2);
}

static void testSchedule() {
    Rig g;
    g.tr.begin(at(0), 1, false, 5, DeviceConfig());
    uint32_t st;
    g.tr.onUploadFailed(at(1), 0);
    CHECK(!g.tr.uploadDue(at(10)) && g.tr.uploadDue(at(11)));
    for (int i = 0; i < 20; ++i) g.tr.onUploadFailed(at(20), 0);
    CHECK(!g.tr.uploadDue(at(659)) && g.tr.uploadDue(at(660)));
    g.tr.onUploadOk(g.tr.makeBatch(at(700), "1"), "{\"server_time\":1,\"config\":null}", at(700), st);
    CHECK(!g.tr.uploadDue(at(1599)) && g.tr.uploadDue(at(1600)));
    for (int i = 0; i < 30; ++i) g.tr.onBattery(3400, at(710));  // economy mode
    g.tr.onUploadOk(g.tr.makeBatch(at(720), "1"), "{}", at(720), st);
    CHECK(!g.tr.uploadDue(at(720 + 3599)) && g.tr.uploadDue(at(720 + 3600)));
    g.tr.onTemperature(5, at(800));
    CHECK(!g.tr.temperatureDue(at(1399)) && g.tr.temperatureDue(at(1400)));
}

static void testBadConfigIgnored() {
    Rig g;
    g.tr.begin(at(0), 1, false, 5, DeviceConfig());
    uint32_t st;
    CHECK(!g.tr.onUploadOk(Batch(), "{\"config\":{\"version\":9,\"shock_report_g\":0.1,\"temp_period_s\":0,"
                                    "\"upload_period_s\":1,\"low_battery_pct\":15}}", at(1), st));
    CHECK(g.tr.config().version == 0 && st == 0);
}

static void testStorageFailure() {
    Rig g;
    g.tr.begin(at(0), 1, false, 5, DeviceConfig());
    g.e.failWrites = true;
    for (uint32_t ms = 0; ms <= 100; ms += 10) g.tr.onLid(true, Now{ms, 0, 0});
    CHECK(!g.tr.storageOk());
}

static void testDamagedRecordDoesNotBlockQueue() {
    Rig g;
    g.tr.begin(at(0), 1, false, 5, DeviceConfig());
    g.e.data[32 + 16] ^= 1;
    const Batch b = g.tr.makeBatch(at(1), "1");
    uint32_t st;
    CHECK(b.json.find("\"events\":[]") != std::string::npos && b.lastEventSeq == 1);
    g.tr.onUploadOk(b, "{}", at(1), st);
    CHECK(g.tr.pendingEvents() == 0);
}

static void testLinkSettings() {
    LinkSettings s;
    CHECK(s.apply("wifi_ssid=Home=5G") && s.wifiSsid == "Home=5G");
    CHECK(s.apply("wifi_pass=") && !s.apply("wifi_pass=short"));
    CHECK(!s.apply("api_url=http://insecure.example") && s.apply("api_url=https://api.example"));
    CHECK(!s.apply("device_key=short") && !s.apply("serial=AB\r\nX") && !s.apply("unknown=1") && !s.apply("junk"));
    CHECK(!s.complete());
    CHECK(s.apply("serial=PP-0001") && s.apply("device_key=0123456789abcdef0123456789abcdef") && s.complete());
}

int main() {
    testShock(); testLid(); testBattery(); testQueue(); testQueueDamage(); testTrackerFlow();
    testRebootWithoutClock(); testLidOpenedWhileOff(); testSchedule(); testBadConfigIgnored();
    testStorageFailure(); testDamagedRecordDoesNotBlockQueue(); testLinkSettings();
    std::printf("%d checks, %d failed\n", checks, failed);
    return failed ? 1 : 0;
}
