#pragma once
#include <string>

#include "device_settings.h"

namespace uplink {
// Connects to Wi-Fi and synchronises the clock if needed, so that events get exact time.
bool connect(const parcel::LinkSettings& link);
// Sends a batch over HTTPS and verifies the certificate. Returns an HTTP code or a negative error.
int post(const parcel::LinkSettings& link, const std::string& body, std::string& response);
void disconnect();
}  // namespace uplink
