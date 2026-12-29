# SM-A260F fuel gauge investigation

These diagnostics are separate from the release build. The snapshot module
only reads the S2MU005 gauge through the bound driver's regmap. It takes
one sample at load time and exposes the saved bytes to root. Repeated reads
of the snapshot file return the same sample. The module has no write path,
timer, charger access or interface for arbitrary register reads.

## Release 10 observations

At 02:05 UTC on 2026-12-29, USB was present, the charger was holding and
current was flowing out of the battery. The gauge reported 80.76% raw
(`0x33af`). Linux displayed 80% as expected. The gauge revision was 3
(the charger has a separate revision ID), data version 3, reset flag clear.
Both A260FXXSEAUJ2 device trees matched age profile 0 on the two capacity
words, accumulator settings and all 106 comparable table bytes. Samsung
[excludes four non-writable addresses from verification](https://github.com/FlominatorGD/android_kernel_samsung_exynos7870/blob/9c0fd37c2512e1e732d8d40cfb22ed2d84041c9d/drivers/battery_v2/s2mu005_fuelgauge.c#L93-L98).
They account for all four differences. This identifies the programmed
profile, but does not establish battery health or the appropriate age step.

Register 0x4a read 0xff (voltage mode). Samsung's
[reference logic](https://github.com/FlominatorGD/android_kernel_samsung_exynos7870/blob/9c0fd37c2512e1e732d8d40cfb22ed2d84041c9d/drivers/battery_v2/s2mu005_fuelgauge.c#L961-L1031)
uses voltage mode near full or empty and returns from high-SOC voltage
mode to current mode (0x10) during normal discharge below 97% UI charge.
Samsung uses the opposite current sign and a processed UI percentage.
Release 10 reads raw SOC and never switches modes. A voltage-sensitive
estimate could track voltage relaxation after charging. One snapshot
cannot establish the chip's mode throughout previous cycles.

## Reproduce the checks

Build out of tree with the exact board kernel build directory, configuration
and toolchain matching the running phone. Verify the kernel build ID and
configuration against the board image. The VM build can have the same
release string with a different configuration.

```sh
module_dir=$(mktemp -d)
cp kernel/gauge/{Makefile,a2core_fg_snapshot.c} "$module_dir/"
make -C "$KERNEL_SRC" ARCH=arm64 LLVM=1 O="$BOARD_OUT" M="$module_dir" modules
```

On the matching test phone, load the verified module once, read
`/sys/module/a2core_fg_snapshot/parameters/snapshot` as root and unload it.
Save the unmodified text on the build host. The offline checker needs
Python 3.10+ and fdtget from device-tree-compiler. Supply a binary stock
DTB extracted from the matching Samsung boot image.

```sh
python3 kernel/gauge/check_profile.py "$SNAPSHOT" "$STOCK_DTB"
python3 kernel/gauge/baseline.py artifacts/charge-test-r10/cycle.csv
python3 tests/test_gauge.py
```

## Proposed controlled comparison

Use the first 96% reading after an observed 98% hold as a repeatable
proxy for the reference transition. In the two existing USB holds, the
next 603 and 606 seconds used an estimated 18.14 and 18.24 mAh for
drops of 7 and 6 points. The script integrates sampled signed battery
current with monotonic timestamps. This is a consistency check from the
same chip, not an independent capacity measurement.

A future supervised trial should first confirm voltage mode during that
window. Restrict a temporary current-mode trial to the same board, gauge
revision, matching profile, normal temperature and voltage, USB online,
charge inhibited and sustained outward current. Record raw SOC, mode,
current, voltage, temperature and charger state. Restore and verify the
original mode on the phone at timeout, unload or any lost precondition,
even if SSH disconnects. Check for a delayed jump after restoration.
Do not reset the gauge, force full, rewrite calibration tables, bypass
the charger or change shutdown thresholds. Compare matched windows and
verify a full cycle before considering a release change.
