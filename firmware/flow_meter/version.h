#pragma once

// Firmware version. Raise it before every release: Zigbee2MQTT only offers an update
// over Zigbee when the new file's version is higher than the one running.
// Read by firmware/tools/make_ota.py and checked against the tag by the release workflow.
#define FW_VERSION_MAJOR 1
#define FW_VERSION_MINOR 1
#define FW_VERSION_PATCH 0

// Identify the update file. Changing either one cuts the boards already installed off
// from updates over Zigbee.
#define OTA_MANUFACTURER_CODE 0x131B  // Espressif
#define OTA_IMAGE_TYPE        0x0F10  // this water flow meter

// 1.2.3 -> 0x01020300
#define FW_FILE_VERSION \
  (((uint32_t)FW_VERSION_MAJOR << 24) | ((uint32_t)FW_VERSION_MINOR << 16) | ((uint32_t)FW_VERSION_PATCH << 8))
