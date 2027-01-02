#if CONFIG_ZB_DELTA_OTA

#include "esp_delta_ota_ops.h"

#include <Arduino.h>
#include <string.h>
#include "esp_delta_ota.h"
#include "esp_partition.h"
#include "flow_logic.h"

namespace {

// A delta starts with this header: magic, SHA-256 of the image it applies to, zeros.
constexpr uint8_t DELTA_MAGIC[4] = {0x10, 0xDE, 0xCD, 0xFC};
constexpr size_t DELTA_HEADER_SIZE = 64;
constexpr uint8_t IMAGE_MAGIC = 0xE9;

enum class Format : uint8_t { UNKNOWN, IMAGE, DELTA };

Format format = Format::UNKNOWN;
uint8_t header[DELTA_HEADER_SIZE];
size_t headerSize = 0;
esp_delta_ota_handle_t patcher = nullptr;
esp_ota_handle_t output = 0;
volatile uint32_t lastDataMs = 0;

void reset() {
  if (patcher != nullptr) {
    esp_delta_ota_deinit(patcher);
    patcher = nullptr;
  }
  if (output != 0) {
    esp_ota_abort(output);
    output = 0;
  }
  format = Format::UNKNOWN;
  headerSize = 0;
}

esp_err_t readRunning(uint8_t *data, size_t size, int offset, void *) {
  return esp_partition_read(esp_ota_get_running_partition(), offset, data, size);
}

esp_err_t writeOutput(const uint8_t *data, size_t size, void *) {
  return esp_ota_write(output, data, size);
}

esp_err_t startPatcher() {
  uint8_t running[32];
  if (memcmp(header, DELTA_MAGIC, sizeof(DELTA_MAGIC)) != 0) {
    Serial.println("Update refused: unknown format");
    return ESP_ERR_INVALID_ARG;
  }
  if (esp_partition_get_sha256(esp_ota_get_running_partition(), running) != ESP_OK || memcmp(header + 4, running, sizeof(running)) != 0) {
    Serial.println("Update refused: this delta was made for another firmware");
    return ESP_ERR_INVALID_VERSION;
  }
  esp_delta_ota_cfg_t config = {};
  config.user_data = &output;  // must not be null for the callbacks with user data
  config.read_cb_with_user_data = readRunning;
  config.write_cb_with_user_data = writeOutput;
  patcher = esp_delta_ota_init(&config);
  return patcher != nullptr ? ESP_OK : ESP_ERR_NO_MEM;
}

}  // namespace

esp_err_t esp_delta_ota_begin(const esp_partition_t *partition, size_t, esp_ota_handle_t *out_handle) {
  reset();
  // Size 0 erases the whole slot now, as the library does without deltas, and not during the transfer.
  esp_err_t err = esp_ota_begin(partition, 0, &output);
  lastDataMs = millis();
  *out_handle = output;
  return err;
}

esp_err_t esp_delta_ota_write(esp_ota_handle_t, const void *data, size_t size) {
  const uint8_t *bytes = static_cast<const uint8_t *>(data);
  lastDataMs = millis();
  if (size == 0) {
    return ESP_OK;
  }
  if (format == Format::UNKNOWN) {
    format = bytes[0] == IMAGE_MAGIC ? Format::IMAGE : Format::DELTA;
    Serial.println(format == Format::IMAGE ? "Update: full image" : "Update: delta");
  }
  if (format == Format::IMAGE) {
    return esp_ota_write(output, bytes, size);
  }

  if (patcher == nullptr) {
    size_t take = min(size, DELTA_HEADER_SIZE - headerSize);
    memcpy(header + headerSize, bytes, take);
    headerSize += take;
    bytes += take;
    size -= take;
    if (headerSize < DELTA_HEADER_SIZE) {
      return ESP_OK;
    }
    esp_err_t err = startPatcher();
    if (err != ESP_OK || size == 0) {
      return err;
    }
  }
  return esp_delta_ota_feed_patch(patcher, bytes, size);
}

esp_err_t esp_delta_ota_end(esp_ota_handle_t) {
  esp_err_t err = ESP_OK;
  if (format == Format::DELTA) {
    err = patcher != nullptr ? esp_delta_ota_finalize(patcher) : ESP_ERR_INVALID_SIZE;
  }
  if (err == ESP_OK) {
    err = esp_ota_end(output);  // checks the whole image
    output = 0;                 // released by esp_ota_end, even when it fails
  }
  reset();
  return err;
}

uint32_t delta_ota_idle_ms() {
  return elapsedMs(millis(), lastDataMs);
}

#endif
