# SM-A260F fuel gauge investigation

## Release 12 automatic operation

The A/B image pairs `automatic.py` with the same supervised kernel module
tested on release 11. A fresh USB charge and a subsequent 98% hold must
both be observed. The supervisor requires four valid discharge readings
spanning at least six seconds, then allows one current-mode window at 96%.
An inherited hold, USB loss before entry, an unstable crossing or a reading
at or below 4.08 V skips the window. The charger and battery watchdog keep
their normal policies regardless of the supervisor.

The kernel's 4.08 V fallback, profile checks, one-hour ceiling, 30-second
heartbeat and restoration checks below also apply to release 12. A clean
return unloads the module. Another window requires a fresh charging event.
A fault during the window stops the service for the rest of the boot.
Check `systemctl status a2core-gauge` and `doas journalctl -b -k -g fg-cycle`.
Do not run the separate bench controller alongside the service.

The release 11 bench run held at 80%, resumed at 79% and reached the
second 98% pause without a USB reconnect. The estimate still corrected
downward after switching back. This is an experimental policy on one
handset and does not establish battery capacity or runtime.

## Snapshot diagnostic

The default standalone Makefile target produces only the snapshot module.
The snapshot module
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

## Controlled comparison

Use the first 96% reading after an observed 98% hold as a repeatable
proxy for the reference transition. In the two existing USB holds, the
next 603 and 606 seconds used an estimated 18.14 and 18.24 mAh for
drops of 7 and 6 points. The script integrates sampled signed battery
current with monotonic timestamps. This is a consistency check from the
same chip, not an independent capacity measurement.

In the ten-minute release 11 trial, current mode moved from 96.985% to
96.277% raw SOC while 18.40 mAh flowed out. The display stayed at 96%.
Ten minutes after restoring voltage mode it read 89.844% (89% displayed)
with another 18.30 mAh out. This suggests a change in estimation. It does
not demonstrate a gain in capacity or runtime.

## Guarded USB cycle on release 11

The optional `a2core_fg_cycle` module and `cycle.py` supervisor test a single
natural 98% → 79% → 98% cycle on the verified board. Both boot slots keep
their normal drivers. The supervisor never writes charger registers, forces
a discharge, changes limits or modifies the battery watchdog. The only
hardware write is the gauge mode byte. **Changing that estimate can affect
when the existing charger and low-battery policies act.** Keep USB power
connected and supervise this test. Do not use it for an unplugged drain.

The first extended run reached an unexpected [charger state](../../generic/README.md#charge-limit)
at 81% and about 3.93 V. Ten earlier automatic restarts occurred around
4.02–4.04 V. The new **4.08 V** return threshold is an experimental margin
for this handset. Replaying the recorded voltage samples crossed it at 95%,
about 27 minutes after switching. Replay cannot predict the subsequent
estimate or prove charging will resume.

1. Loading the module checks the board, bound drivers, revisions, voltage
   mode, reset flags, capacity words, accumulator and a checksum of all 110
   table bytes from the verified handset. Load alone leaves the gauge alone.
2. The supervisor records the natural 98% pause, checks for stable outward
   current, then requests current mode once at the first displayed 96%.
   The kernel rechecks the profile, live SOC, temperature, voltage, current
   and exact USB hold registers before writing and verifying 0x10.
3. Current mode requires more than 4.08 V at entry. The kernel checks every
   second and returns to voltage mode (0xff) on the first valid reading at
   or below 4.08 V (RVBAT ≤ 33423). It cannot re-enter on a voltage rebound.
   A separate exit applies at 79%, on lost USB or hold, faults, temperature
   outside 10 to under 38 °C, voltage outside approximately 3.90–4.20 V,
   discharge outside (0, 500] mA, a missed 30-second heartbeat, one hour,
   stop or orderly shutdown. Normal unload is blocked until restoration
   is verified. Failed restoration keeps the guard loaded and retrying while
   the kernel runs. It cannot guarantee recovery after a hard power loss.
4. A pass requires observed current mode, verified voltage fallback (reason 9),
   a hold through 80%, a 79% reading, negative current and a return to the
   98% hold. The supervisor allows up to two minutes for charging to start
   after reaching 79%. It verifies voltage mode and unloads the module.
   A return for another reason cannot pass the fallback test.

Build in a fresh directory with the board configuration and build ID checks
above. The system running the test must be the matching release 11 handset.

```sh
module_dir=$(mktemp -d)
cp kernel/gauge/{Makefile,*.c,cycle.h,cycle.py} "$module_dir/"
make -C "$KERNEL_SRC" ARCH=arm64 LLVM=1 O="$BOARD_OUT" M="$module_dir" FG_CYCLE=1 modules
(cd "$module_dir" && sha256sum a2core_fg_cycle.ko cycle.py > SHA256SUMS)
```

For an authorized bench run, stage only the cycle module, supervisor and
manifest in a fresh root-only runtime directory. Verify the manifest and
the release, confirm no other trial is active and check for existing
records first. Use a new root-only `/state/fg-fallback-r11` directory on the
mounted state partition. Keep any earlier data. Run `python3 -IB cycle.py run`
in the runtime directory under a transient systemd service with no restart,
a 12-hour service limit, a 40-second stop timeout and `python3 -IB cycle.py
cleanup` as the stop-post action. Capture output to the state directory.
The CSV uses exclusive creation and syncs at transitions and every 30 seconds.
A failed or ambiguous start must be investigated before any repeat.

Read `/sys/module/a2core_fg_cycle/parameters/sample` as root for the mode,
raw SOC, ownership, reason and initial raw SOC. Divide the raw values by
16384 and multiply by 100. The CSV phase names describe the state **before**
processing each sample. Use the observed mode and charger readings at the
transition. Reasons in `cycle.h` are 0 running or idle, 1 reached 79%, 2 time
limit, 3 heartbeat expired, 4 stop, 5 mode write failure, 6 gauge mismatch,
7 power mismatch, 8 out of range and 9 voltage fallback. The kernel logs
the triggering raw voltage and charger status for sensor-based exits. Divide
`raw_vbat` by 8192 for volts. Confirm mode 255 and ownership 0 before unload.
Treat any unverified restoration as a fault and keep power connected.
