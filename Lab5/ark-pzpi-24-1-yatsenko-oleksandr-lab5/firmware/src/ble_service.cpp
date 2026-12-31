#include "ble_service.h"

#include <BLE2902.h>
#include <BLEDevice.h>
#include <BLESecurity.h>
#include <BLEServer.h>

namespace {
constexpr char kService[] = "7d2f0001-5a1c-4e0b-9c55-3f1d8a6b2e10";
constexpr char kStatus[] = "7d2f0002-5a1c-4e0b-9c55-3f1d8a6b2e10";   // read, notify: JSON
constexpr char kSetting[] = "7d2f0003-5a1c-4e0b-9c55-3f1d8a6b2e10";  // write: key=value
constexpr char kCommand[] = "7d2f0004-5a1c-4e0b-9c55-3f1d8a6b2e10";  // write: command name
constexpr char kResult[] = "7d2f0005-5a1c-4e0b-9c55-3f1d8a6b2e10";   // read: ok | error

BLECharacteristic *status, *result;
volatile bool linked = false;

class ServerEvents : public BLEServerCallbacks {
    void onConnect(BLEServer*) override { linked = true; }
    void onDisconnect(BLEServer*) override {
        linked = false;
        BLEDevice::startAdvertising();
    }
};

class WriteHandler : public BLECharacteristicCallbacks {
public:
    explicit WriteHandler(std::function<bool(const std::string&)> fn) : fn_(fn) {}
    void onWrite(BLECharacteristic* c) override { result->setValue(fn_(c->getValue()) ? "ok" : "error"); }

private:
    std::function<bool(const std::string&)> fn_;
};
}  // namespace

bool BleService::connected() const { return linked; }

void BleService::begin(const std::string& name, uint32_t pin, std::function<bool(const std::string&)> onSetting,
                       std::function<bool(const std::string&)> onCommand) {
    BLEDevice::init(name);
    BLEDevice::setMTU(247);
    BLEDevice::setEncryptionLevel(ESP_BLE_SEC_ENCRYPT_MITM);
    BLESecurity security;
    security.setStaticPIN(pin);
    security.setAuthenticationMode(ESP_LE_AUTH_REQ_SC_MITM_BOND);

    BLEServer* server = BLEDevice::createServer();
    server->setCallbacks(new ServerEvents());
    BLEService* service = server->createService(kService);
    const uint16_t secure = ESP_GATT_PERM_READ_ENC_MITM | ESP_GATT_PERM_WRITE_ENC_MITM;
    status = service->createCharacteristic(kStatus, BLECharacteristic::PROPERTY_READ | BLECharacteristic::PROPERTY_NOTIFY);
    BLE2902* cccd = new BLE2902();
    cccd->setAccessPermissions(secure);
    status->addDescriptor(cccd);
    result = service->createCharacteristic(kResult, BLECharacteristic::PROPERTY_READ);
    BLECharacteristic* setting = service->createCharacteristic(kSetting, BLECharacteristic::PROPERTY_WRITE);
    BLECharacteristic* command = service->createCharacteristic(kCommand, BLECharacteristic::PROPERTY_WRITE);
    setting->setCallbacks(new WriteHandler(onSetting));
    command->setCallbacks(new WriteHandler(onCommand));
    for (BLECharacteristic* c : {status, result, setting, command}) c->setAccessPermissions(secure);
    service->start();
    BLEDevice::getAdvertising()->addServiceUUID(kService);
    BLEDevice::startAdvertising();
    running_ = true;
}

void BleService::notifyStatus(const std::string& json) {
    if (!running_) return;
    status->setValue(json);
    if (linked) status->notify();
}

void BleService::end() {
    if (!running_) return;
    running_ = false;
    BLEDevice::deinit(true);  // memory is released for good: BLE starts again only after a reboot
}
