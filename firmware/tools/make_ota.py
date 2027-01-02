#!/usr/bin/env python3
"""Wrap firmware.bin in a Zigbee OTA file and write the index Zigbee2MQTT reads.

    python3 firmware/tools/make_ota.py firmware/.pio/build/xiao_esp32c6/firmware.bin dist \
        [--tag v1.2.0] [--base-url https://.../download/v1.2.0/] [--delta-from 1.1.0=old/firmware.bin ...]

The version, manufacturer code and image type come from flow_meter/version.h.
Use firmware.bin, never firmware.factory.bin (that one also holds the bootloader).

--delta-from also writes a small file with only the differences. It applies to that exact
firmware.bin and no other build of the same version. Needs detools (pip install detools).
"""
import argparse
import hashlib
import io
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
DELTA_MAGIC = 0xFCCDDE10  # see flow_meter/delta_ota.cpp
DELTA_HEADER_SIZE = 64


def read_defines():
    text = VERSION_H.read_text()
    return {name: int(value, 0) for name, value in re.findall(r"^#define\s+(\w+)\s+(0x[0-9A-Fa-f]+|\d+)\b", text, re.M)}


def check_firmware(firmware):
    if len(firmware) < 24 or firmware[0] != 0xE9 or struct.unpack_from("<H", firmware, 12)[0] != ESP32C6_CHIP_ID:
        sys.exit("Not an ESP32-C6 application image")
    # Bytes 32-35: esp_app_desc magic, only present at this offset in an application (not in a factory image)
    if firmware[32:36] != b"\x32\x54\xcd\xab":
        sys.exit("No application descriptor: use firmware.bin, not firmware.factory.bin")
    if len(firmware) > APP_PARTITION_SIZE:
        sys.exit(f"Firmware too large for the OTA partition: {len(firmware)} > {APP_PARTITION_SIZE} bytes")


def image_hash(firmware):
    """SHA-256 that ends an application image: esp_partition_get_sha256() on the board."""
    if firmware[23] != 1:
        sys.exit("Application image without SHA-256")
    end = 24
    for _ in range(firmware[1]):
        end += 8 + struct.unpack_from("<I", firmware, end + 4)[0]
    end = (end + 16) & ~15  # checksum byte, padded to 16 bytes
    digest = firmware[end:end + 32]
    if hashlib.sha256(firmware[:end]).digest() != digest:
        sys.exit("Application image is damaged: wrong SHA-256")
    return digest


def make_delta(old, new):
    import detools

    patch = io.BytesIO()
    detools.create_patch(io.BytesIO(old), io.BytesIO(new), patch, compression="heatshrink")
    result = io.BytesIO()
    detools.apply_patch(io.BytesIO(old), io.BytesIO(patch.getvalue()), result)
    if result.getvalue() != new:
        sys.exit("The delta does not give back the new firmware")
    header = struct.pack("<I", DELTA_MAGIC) + image_hash(old)
    return header.ljust(DELTA_HEADER_SIZE, b"\0") + patch.getvalue()


def to_file_version(version):
    return version[0] << 24 | version[1] << 16 | version[2] << 8


def wrap(payload, file_version, defines):
    element = struct.pack("<HI", 0x0000, len(payload)) + payload  # tag 0 = upgrade image
    header = HEADER.pack(
        0x0BEEF11E, 0x0100, HEADER.size, 0, defines["OTA_MANUFACTURER_CODE"], defines["OTA_IMAGE_TYPE"],
        file_version, 0x0002, MODEL_ID.encode(), HEADER.size + len(element),
    )
    return header + element


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("firmware", type=Path)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("--tag", help="fail unless this release tag matches version.h")
    parser.add_argument("--base-url", default="", help="where the .ota file will be downloaded from (default: Zigbee2MQTT's data folder)")
    parser.add_argument("--delta-from", action="append", default=[], metavar="VERSION=FILE", help="also make a delta from this older firmware.bin (repeatable)")
    args = parser.parse_args()

    defines = read_defines()
    firmware = args.firmware.read_bytes()
    check_firmware(firmware)
    numbers = tuple(defines[f"FW_VERSION_{part}"] for part in ("MAJOR", "MINOR", "PATCH"))
    version, file_version = ".".join(map(str, numbers)), to_file_version(numbers)
    if args.tag and args.tag != f"v{version}":
        sys.exit(f"Tag {args.tag} does not match version.h (v{version})")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    name = f"water-flow-meter-zigbee-v{version}"
    index = []

    def add(file_name, payload, **limits):
        image = wrap(payload, file_version, defines)
        (args.output_dir / file_name).write_bytes(image)
        index.append({
            "fileName": file_name,
            "fileVersion": file_version,
            "fileSize": len(image),
            "url": args.base_url + file_name,
            "imageType": defines["OTA_IMAGE_TYPE"],
            "manufacturerCode": defines["OTA_MANUFACTURER_CODE"],
            "modelId": MODEL_ID,
            "sha512": hashlib.sha512(image).hexdigest(),
            **limits,
        })
        print(f"{file_name}: version 0x{file_version:08X}, {len(image)} bytes")

    # Zigbee2MQTT takes the first entry that fits: deltas first, each for one version only.
    for item in args.delta_from:
        old_version, _, path = item.partition("=")
        if not re.fullmatch(r"\d+\.\d+\.\d+", old_version) or not path:
            parser.error(f"--delta-from {item}: expected VERSION=FILE")
        old = Path(path).read_bytes()
        check_firmware(old)
        old_file_version = to_file_version(tuple(map(int, old_version.split("."))))
        if old_file_version >= file_version:
            sys.exit(f"{old_version} is not older than {version}")
        add(f"{name}-from-v{old_version}.ota", make_delta(old, firmware), minFileVersion=old_file_version, maxFileVersion=old_file_version)
    add(f"{name}.ota", firmware)
    (args.output_dir / "ota_index.json").write_text(json.dumps(index, indent=2) + "\n")


if __name__ == "__main__":
    main()
