#include "uplink.h"

#include <HTTPClient.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <time.h>

#include "server_ca.h"

namespace uplink {

bool connect(const parcel::LinkSettings& link) {
    if (WiFi.status() != WL_CONNECTED) {
        WiFi.persistent(false);
        WiFi.mode(WIFI_STA);
        WiFi.begin(link.wifiSsid.c_str(), link.wifiPass.empty() ? nullptr : link.wifiPass.c_str());
        const uint32_t start = millis();
        while (WiFi.status() != WL_CONNECTED) {
            if (millis() - start > 15000) return false;
            vTaskDelay(pdMS_TO_TICKS(100));
        }
    }
    if (time(nullptr) < 1700000000) {
        configTime(0, 0, "pool.ntp.org", "time.google.com");
        for (int i = 0; i < 50 && time(nullptr) < 1700000000; ++i) vTaskDelay(pdMS_TO_TICKS(100));
        // If NTP is unavailable, the time comes in the server reply.
    }
    return true;
}

int post(const parcel::LinkSettings& link, const std::string& body, std::string& response) {
    WiFiClientSecure tls;
    tls.setCACert(kServerCa);
    HTTPClient http;
    http.setConnectTimeout(10000);
    http.setTimeout(15000);
    if (!http.begin(tls, (link.apiUrl + "/api/v1/telemetry/batch").c_str())) return -1;
    http.addHeader("Content-Type", "application/json");
    http.addHeader("X-Device-Serial", link.serial.c_str());
    http.addHeader("X-Device-Key", link.deviceKey.c_str());
    const int code = http.POST(reinterpret_cast<uint8_t*>(const_cast<char*>(body.data())), body.size());
    if (code == 200) response = http.getString().c_str();
    http.end();
    return code;
}

void disconnect() {
    WiFi.disconnect(true);
    WiFi.mode(WIFI_OFF);
}

}  // namespace uplink
