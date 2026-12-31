// ParcelPass: sensor of the digital parcel passport (ESP32 + MPU6050 + DS18B20 + reed switch).
//
// loop() reads the sensors; a separate task sends batches, so shocks are recorded during uploads too.
#include <Arduino.h>
#include <LittleFS.h>
#include <Wire.h>
#include <driver/gpio.h>
#include <esp_sleep.h>
#include <esp_timer.h>
#include <sys/time.h>
#include <time.h>

#include <atomic>

#include "ble_service.h"
#include "board.h"
#include "ds18b20.h"
#include "mpu6050.h"
#include "storage.h"
#include "tracker.h"
#include "uplink.h"

namespace {

constexpr uint32_t kEventSlots = 1024, kReadingSlots = 4096;
constexpr uint32_t kServiceWindowMs = 3 * 60 * 1000;
constexpr uint32_t kSleepUs = 200 * 1000;  // less than the 340 ms that fit in the accelerometer FIFO
constexpr uint32_t kBatteryPeriodMs = 60 * 1000;
constexpr uint32_t kIdleMhz = 80, kUploadMhz = 240;

SegmentedFile eventFile("ev"), readingFile("tr");
parcel::Tracker tracker(eventFile, kEventSlots, readingFile, kReadingSlots);
SettingsStore store;
parcel::LinkSettings activeLink, linkDraft;
Mpu6050 imu;
Ds18b20 thermometer(board::kOneWire);
BleService ble;

SemaphoreHandle_t lock;  // protects tracker, store and activeLink
std::atomic<bool> uploading(false), uploadNow(false), restartNow(false), imuOk(false);
std::atomic<int> lastHttp(0);
TaskHandle_t uplinkTask;

struct Guard {
    Guard() { xSemaphoreTake(lock, portMAX_DELAY); }
    ~Guard() { xSemaphoreGive(lock); }
};

parcel::Now now() {
    const uint64_t ms = esp_timer_get_time() / 1000;  // 64 bits: the counter does not overflow
    const time_t unixTime = time(nullptr);
    return {static_cast<uint32_t>(ms), static_cast<uint32_t>(ms / 1000),
            unixTime > 1700000000 ? static_cast<uint32_t>(unixTime) : 0};
}

std::string statusJson() {
    char buf[240];
    snprintf(buf, sizeof(buf),
             "{\"fw\":\"%s\",\"battery\":%u,\"lid\":\"%s\",\"events\":%u,\"readings\":%u,\"dropped\":%u,"
             "\"http\":%d,\"imu\":%s,\"storage\":%s,\"ready\":%s}",
             board::kFirmware, tracker.battery().level(), tracker.lidOpen() ? "open" : "closed",
             static_cast<unsigned>(tracker.pendingEvents()), static_cast<unsigned>(tracker.pendingReadings()),
             static_cast<unsigned>(tracker.dropped()), lastHttp.load(), imuOk ? "true" : "false",
             tracker.storageOk() ? "true" : "false", activeLink.complete() ? "true" : "false");
    return buf;
}

bool onBleSetting(const std::string& line) {
    Guard g;
    return linkDraft.apply(line);  // takes effect after the apply command
}

bool onBleCommand(const std::string& name) {
    Guard g;
    if (name == "apply") {
        if (!linkDraft.complete()) return false;
        activeLink = linkDraft;
        store.saveLink(activeLink);
        uploadNow = true;
    } else if (name == "upload") {
        uploadNow = true;
    } else if (name == "reboot") {
        restartNow = true;
    } else if (name == "factory_reset") {
        store.factoryReset();
        restartNow = true;
    } else {
        return false;
    }
    return true;
}

void runUpload() {
    parcel::LinkSettings target;
    { Guard g; target = activeLink; }
    bool more = target.complete();
    if (more && !uplink::connect(target)) {
        lastHttp = 0;
        Guard g;
        tracker.onUploadFailed(now(), esp_random());
        more = false;
    }
    while (more) {
        parcel::Batch batch;
        { Guard g; batch = tracker.makeBatch(now(), board::kFirmware); }
        std::string response;
        const int code = uplink::post(target, batch.json, response);
        lastHttp = code;
        Guard g;
        if (code != 200) {
            tracker.onUploadFailed(now(), esp_random());
            break;
        }
        uint32_t serverTime = 0;
        if (tracker.onUploadOk(batch, response, now(), serverTime)) store.saveConfig(tracker.config());
        if (serverTime && now().unixS == 0) {
            const timeval tv = {static_cast<time_t>(serverTime), 0};
            settimeofday(&tv, nullptr);
        }
        more = tracker.pendingEvents() || tracker.pendingReadings();
    }
    uplink::disconnect();
}

void uplinkLoop(void*) {
    for (;;) {
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
        setCpuFrequencyMhz(kUploadMhz);  // encryption ends sooner, so the radio is on for less time
        runUpload();
        setCpuFrequencyMhz(kIdleMhz);
        uploading = false;
    }
}

void readMotion() {
    static Mpu6050::Sample samples[Mpu6050::kMaxSamples];
    static uint32_t retryAt = 0;
    if (!imuOk) {
        if (static_cast<int32_t>(millis() - retryAt) < 0) return;
        retryAt = millis() + 5000;
        imuOk = imu.begin();
        return;
    }
    const int n = imu.readFifo(samples, Mpu6050::kMaxSamples);
    static uint8_t errors = 0;
    if (n < 0) {
        if (++errors >= 5) { errors = 0; imuOk = false; }
        return;
    }
    errors = 0;
    Guard g;
    const parcel::Now t = now();
    for (int i = 0; i < n; ++i) tracker.onAccel(samples[i].x, samples[i].y, samples[i].z, t);
}

void readLid() {
    const bool open = digitalRead(board::kReed) == HIGH;
    Guard g;
    const bool before = tracker.lidOpen();
    tracker.onLid(open, now());
    if (tracker.lidOpen() != before) store.saveLid(tracker.lidOpen());
}

void readTemperature() {
    static uint32_t startedAt = 0;
    static bool converting = false;
    static uint32_t retryAt = 0;
    if (!converting) {
        bool due;
        { Guard g; due = tracker.temperatureDue(now()); }
        if (!due || static_cast<int32_t>(millis() - retryAt) < 0) return;
        converting = thermometer.startConversion();
        startedAt = millis();
        retryAt = millis() + 5000;  // no sensor: try again in 5 s
    } else if (millis() - startedAt >= 800) {
        converting = false;
        float celsius;
        if (!thermometer.readCelsius(celsius)) return;
        Guard g;
        tracker.onTemperature(celsius, now());
    }
}

void readBattery() {
    static uint32_t readAt = 0;
    if (uploading || (readAt && millis() - readAt < kBatteryPeriodMs)) return;  // Wi-Fi lowers the voltage
    readAt = millis() | 1;
    uint32_t sum = 0;
    for (int i = 0; i < 16; ++i) sum += analogReadMilliVolts(board::kBattery);
    Guard g;
    tracker.onBattery(static_cast<uint16_t>(sum / 16 * board::kBatteryDivider), now());
}

void lightSleep() {
    // Wake up on the timer or as soon as the reed switch changes.
    const gpio_num_t reed = static_cast<gpio_num_t>(board::kReed), button = static_cast<gpio_num_t>(board::kButton);
    gpio_wakeup_enable(reed, digitalRead(board::kReed) ? GPIO_INTR_LOW_LEVEL : GPIO_INTR_HIGH_LEVEL);
    gpio_wakeup_enable(button, GPIO_INTR_LOW_LEVEL);
    esp_sleep_enable_gpio_wakeup();
    esp_sleep_enable_timer_wakeup(kSleepUs);
    Serial.flush();
    if (esp_light_sleep_start() != ESP_OK) delay(10);  // the radio is still switching off
}

}  // namespace

void setup() {
    Serial.begin(115200);
    setCpuFrequencyMhz(kIdleMhz);
    pinMode(board::kReed, INPUT_PULLUP);
    pinMode(board::kButton, INPUT_PULLUP);
    lock = xSemaphoreCreateMutex();
    Wire.begin(board::kSda, board::kScl, 400000);
    imuOk = imu.begin();
    thermometer.begin();

    const bool fsOk = LittleFS.begin(true);
    store.begin();
    activeLink = linkDraft = store.loadLink();
    const bool ok = tracker.begin(now(), store.nextBoot(), store.lidOpen(), esp_random(), store.loadConfig());
    Serial.printf("ParcelPass %s  fs=%d buffer=%d imu=%d BLE PIN %06u\n", board::kFirmware, fsOk, ok, imuOk.load(),
                  static_cast<unsigned>(store.blePin()));

    const std::string name = "ParcelPass-" + (activeLink.serial.empty() ? std::string("new") : activeLink.serial);
    ble.begin(name, store.blePin(), onBleSetting, onBleCommand);
    // Core 1 is shared with loop(): a long TLS handshake on core 0 would trigger its idle watchdog.
    xTaskCreatePinnedToCore(uplinkLoop, "uplink", 12288, nullptr, 1, &uplinkTask, 1);
}

void loop() {
    static uint32_t statusAt = 0;
    readMotion();
    readLid();
    readTemperature();
    readBattery();

    bool due, busy, provisioned;
    {
        Guard g;
        due = tracker.uploadDue(now());
        busy = tracker.busy();
        provisioned = activeLink.complete();
        if (ble.running() && millis() - statusAt >= 1000) {
            statusAt = millis();
            ble.notifyStatus(statusJson());
        }
    }
    if (restartNow && !uploading) {
        while (digitalRead(board::kButton) == LOW) delay(10);  // GPIO0 selects the bootloader at startup
        delay(300);  // lets the phone receive the write confirmation
        ESP.restart();
    }
    if (provisioned && !uploading && (due || uploadNow.exchange(false))) {
        uploading = true;
        xTaskNotifyGive(uplinkTask);
    }
    if (ble.running() && provisioned && !ble.connected() && !uploading && millis() > kServiceWindowMs) ble.end();
    if (!ble.running() && digitalRead(board::kButton) == LOW) restartNow = true;  // opens the service window again

    if (ble.running() || uploading || busy) delay(10);
    else lightSleep();
}
