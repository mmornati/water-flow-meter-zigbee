#!/usr/bin/env python3
"""Wrap firmware.bin in a Zigbee OTA file and write the index Zigbee2MQTT reads.

    python3 firmware/tools/make_ota.py firmware/.pio/build/xiao_esp32c6/firmware.bin dist \
        [--tag v1.1.0] [--base-url https://.../download/v1.1.0/]

The version, manufacturer code and image type come from flow_meter/version.h.
Use firmware.bin, never firmware.factory.bin (that one also holds the bootloader).
"""
import argparse
import hashlib
import json
import re
import struct
import sys
from pathlib import Path

VERSION_H = Path(__file__).resolve().parent.parent / "flow_meter" / "version.h"
MODEL_ID = "C6WaterFlowMeter"
HEADER = struct.Struct("<IHHHHHIH32sI")  # Zigbee OTA file header without optional fields
APP_PARTITION_SIZE = 0x140000  # app0/app1 in zigbee_zczr.csv
ESP32C6_CHIP_ID = 13


def read_defines():
    text = VERSION_H.read_text()
    return {name: int(value, 0) for name, value in re.findall(r"^#define\s+(\w+)\s+(0x[0-9A-Fa-f]+|\d+)\b", text, re.M)}


def build(firmware, defines):
    if len(firmware) < 24 or firmware[0] != 0xE9 or struct.unpack_from("<H", firmware, 12)[0] != ESP32C6_CHIP_ID:
        sys.exit("Not an ESP32-C6 application image")
    # Bytes 32-35: esp_app_desc magic, only present at this offset in an application (not in a factory image)
    if firmware[32:36] != b"\x32\x54\xcd\xab":
        sys.exit("No application descriptor: use firmware.bin, not firmware.factory.bin")
    if len(firmware) > APP_PARTITION_SIZE:
        sys.exit(f"Firmware too large for the OTA partition: {len(firmware)} > {APP_PARTITION_SIZE} bytes")
    version = tuple(defines[f"FW_VERSION_{part}"] for part in ("MAJOR", "MINOR", "PATCH"))
    file_version = version[0] << 24 | version[1] << 16 | version[2] << 8
    element = struct.pack("<HI", 0x0000, len(firmware)) + firmware  # tag 0 = upgrade image
    header = HEADER.pack(
        0x0BEEF11E, 0x0100, HEADER.size, 0, defines["OTA_MANUFACTURER_CODE"], defines["OTA_IMAGE_TYPE"],
        file_version, 0x0002, MODEL_ID.encode(), HEADER.size + len(element),
    )
    return ".".join(map(str, version)), file_version, header + element


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("firmware", type=Path)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("--tag", help="fail unless this release tag matches version.h")
    parser.add_argument("--base-url", default="", help="where the .ota file will be downloaded from (default: Zigbee2MQTT's data folder)")
    args = parser.parse_args()

    defines = read_defines()
    version, file_version, image = build(args.firmware.read_bytes(), defines)
    if args.tag and args.tag != f"v{version}":
        sys.exit(f"Tag {args.tag} does not match version.h (v{version})")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    name = f"water-flow-meter-zigbee-v{version}.ota"
    (args.output_dir / name).write_bytes(image)
    index = [{
        "fileName": name,
        "fileVersion": file_version,
        "fileSize": len(image),
        "url": args.base_url + name,
        "imageType": defines["OTA_IMAGE_TYPE"],
        "manufacturerCode": defines["OTA_MANUFACTURER_CODE"],
        "modelId": MODEL_ID,
        "sha512": hashlib.sha512(image).hexdigest(),
    }]
    (args.output_dir / "ota_index.json").write_text(json.dumps(index, indent=2) + "\n")
    print(f"{name}: version 0x{file_version:08X}, {len(image)} bytes")


if __name__ == "__main__":
    main()
