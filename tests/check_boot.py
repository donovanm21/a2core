"""Verify the Android boot header, Samsung DTBH table and ARM64 EFI loader."""
from pathlib import Path
import struct
import sys


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def verify(build):
    image = (build / "u-boot-a2corelte.img").read_bytes()
    binary = (build / "out/u-boot-nodtb.bin").read_bytes()
    tree = (build / "out/u-boot.dtb").read_bytes()
    magic, size, _, ramdisk, _, second, _, _, page, dt_size = struct.unpack_from("<8s9I", image)
    check(magic == b"ANDROID!" and page == 2048, "Invalid Samsung boot header")
    check(ramdisk == second == 0 and size == len(binary) > 0, "Unexpected boot components")
    check(image[page:page + size] == binary, "U-Boot payload mismatch")
    start = page + (size + page - 1) // page * page
    table = image[start:]
    check(len(table) == dt_size and dt_size >= 44, "Bad device table size")
    header, version, count, chip, _, _, low, high, offset, padded, _ = struct.unpack_from("<4s10I", table)
    check((header, version, count) == (b"DTBH", 2, 1), "Invalid Samsung device table")
    check((chip, low, high) == (7870, 0, 255), "Unexpected target chip or revision")
    check(offset == page and len(tree) <= padded == dt_size - offset, "Invalid DTB range")
    check(table[offset:offset + len(tree)] == tree, "Device tree mismatch")
    loader = (build / "BOOTAA64.EFI").read_bytes()
    pe = struct.unpack_from("<I", loader, 60)[0]
    check(loader[:2] == b"MZ" and loader[pe:pe + 6] == b"PE\0\0\x64\xaa", "Expected ARM64 PE")
    check(struct.unpack_from("<H", loader, pe + 24 + 68)[0] == 10, "Expected EFI application")
    print("Verified Android image, Exynos 7870 DTBH payload and ARM64 EFI loader")


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
