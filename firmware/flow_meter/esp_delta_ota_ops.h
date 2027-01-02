#pragma once

// Included by arduino-esp32's Zigbee library when CONFIG_ZB_DELTA_OTA is set (platformio.ini):
// it then hands every Zigbee update to these three functions. The library doesn't ship them.
// This version takes a full image or a delta against the running one (firmware/tools/make_ota.py).

#include "esp_err.h"
#include "esp_ota_ops.h"

esp_err_t esp_delta_ota_begin(const esp_partition_t *partition, size_t image_size, esp_ota_handle_t *out_handle);
esp_err_t esp_delta_ota_write(esp_ota_handle_t handle, const void *data, size_t size);
esp_err_t esp_delta_ota_end(esp_ota_handle_t handle);

// Milliseconds since the update started or last received data.
uint32_t delta_ota_idle_ms();
