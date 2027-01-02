# Build Mobile Linux for the SM-A260F

[Project overview](README.md) · [Installation](INSTALL.md) · [Release process](RELEASES.md)

## Reusable image

Start here to build a clean phone server. The later private root and microSD
sections document the original port. They use separate credentials and
are unnecessary for the reusable image.

On a prepared x86-64 Linux host, run the following from the repository root.
Review the [kernel](#build-the-server-kernel), [QEMU](#boot-test-without-a-phone),
[display](#phone-status-screen) and [bootloader](#build-u-boot-and-the-microsd-image)
requirements first. The scripts expect a local tool cache. In particular,
`scripts/build-rootfs` looks under `~/.cache/mobile-linux/a2-build/test-tools/`
for `usr/bin/qemu-system-aarch64` and a static ARM64 `initrd/usr/bin/busybox`.
The environment files shown below are local toolchain examples and are
outside the checkout.

| Step | Host command | Result |
| --- | --- | --- |
| 1 | `./scripts/build-kernel` | Board kernel, device tree and matching modules |
| 2 | `./scripts/prepare-rootfs` | Package cache and separate QEMU kernel |
| 3 | `./scripts/build-uboot` | Phone bootloader and EFI loader |
| 4 | `./scripts/build-internal-test-uboot` | U-Boot for the VM's internal disk test |
| 5 | `./scripts/build-generic` | Clean single-root image under `artifacts/generic/` |
| 6 | `python3 tests/check_generic_artifact.py` | Check the packaged filesystem and defaults |
| 7 | `./scripts/test-generic` then `./scripts/test-generic --internal` | Test enrollment and internal boot on disposable copies |
| 8 | `./scripts/package-installer` | Installer archive and SHA-256 checksum under `artifacts/` |

At step 5, choose a [build profile](#build-profiles) and review the
[container requirements](containers/README.md#build-and-test) if using Podman.
For two roots, follow [A/B packaging and signing](MAINTENANCE.md#ab-releases-and-rollback)
after testing the generic base. Keep the VM kernel and the test U-Boot on
the host. The generic image omits saved Wi-Fi and SSH credentials.
See [additional tests](generic/README.md#build-and-test) for the simulated radio.

## Build profiles

Choose components at step 5 with Python 3.11 or newer. Preview the exact
selection without downloading packages or changing images.

```sh
./scripts/build-generic --profile minimal --enable containers --print-features
./scripts/build-generic --profile full --disable web-updates --print-features
./scripts/build-generic --profile profiles/cli.toml --print-features
```

Remove `--print-features` to build. Each build replaces the generic artifacts
in this checkout. Use the same options with `./scripts/build-patch` to refresh
packages and run the VM checks. Use a separate build directory or checkout
for each variant you want to retain.

| Feature | minimal | standard (default) | full | Effect |
| --- | --- | --- | --- | --- |
| `containers` | off | off | on | Rootless Podman, dedicated app account, storage and CLI |
| `container-ui` | off | off | on | Container tab, management API, socket and catalog autostart. Requires `containers` |
| `web-updates` | off | on | on | A/B Maintenance download and upgrade controls, routes and pull service |
| `gauge` | off | on | on | Automatic current-mode measurement with voltage fallback on 6.18 A/B releases from 12 onward |

The single-root image records the two A/B choices for later packaging.
All profiles retain Wi-Fi setup, enrollment, dashboard, SSH, web terminal,
firewall, charge limits and low-battery shutdown. Signed manual updates,
boot assessment and rollback remain available on A/B images. The historical
6.15 kernel defaults to `gauge = false` and rejects enabling it.

Copy [profiles/cli.toml](profiles/cli.toml) for a downstream build. A file
contains one `[features]` table with boolean values. Omitted keys inherit
`standard`. Paths resolve from the caller's working directory. Repeat
`--enable NAME` or `--disable NAME` to override the profile. Disabling
`containers` removes its UI too. Unknown names, conflicting flags, and
enabling the UI without Podman stop the build before it starts.
The existing `--containers` shortcut enables both container features.
`A2CORE_CONTAINERS=1` still works as the base when no profile is given.

After building, inspect `/etc/a2core-features.json` in the image or
`features.json` in the installer kit. [A/B packaging](MAINTENANCE.md#ab-releases-and-rollback)
reads the selection from the verified generic root and signs it in
`manifest.json`. Rebuild an older base once to add this metadata.
Keep a downstream signing key and matching release feed for each product.
On a device running the feature-aware updater, both manual staging and
browser updates require the same resolved flags in the signed release.
Missing metadata or a different selection stops staging. Plan a fresh
install and backup if changing profiles. Older devices only gain this
check after booting an updated system.

## Reference material

- [Board identification](#hardware-verified-over-usb) and [charging](#hardware-charge-control)
- [Private filesystem](#build-the-private-arm64-filesystem) and [original private terminal](console/README.md)
- [Internal disk layout](#build-and-test-the-internal-userdata-image) and [stock recovery](#stock-recovery-files)
- [First hardware boot](#first-hardware-boot) and [console design notes](CONSOLE-REVIEW.md)

## Hardware verified over USB

On 2026-12-26, an authorized ADB session confirmed the following details.

| Property | Observed value |
| --- | --- |
| Device and product | `a2corelte` / `a2coreltejx` |
| Hardware | `samsungexynos7870`, 8 CPU cores, 8 GB internal storage |
| Android | 8.1.0, build `OPR6.A260FXXSEAUJ2` |
| Stock kernel | `3.18.91-15641782-QB44375507` |
| Bootloader version | `A260FXXSEAUJ2` |
| Initial boot state | Locked, verified boot green, OEM unlocking disabled |
| Recovery check after reconnect | Android reported unlocked, verified boot orange, OEM unlocking enabled |
| Sales code and CSC | XFV, South Africa, A260FOJMEAUI2 |
| Baseband | A260FJVSEAUI1 |

Stock Android advertises 32-bit application ABIs. The native Nura target
uses 64-bit ARM. A [USB charging test](#usb-charging-test) confirmed
net charging while Linux and SSH were running.

## Native Linux support

The [A2 Core port](https://wiki.nura.eco/wiki/Samsung_Galaxy_A2_Core_\(samsung-a2corelte\))
uses Nura's [Samsung Exynos 7 port](https://wiki.nura.eco/wiki/Samsung_Exynos_7_\(samsung-exynos7\)).
Its status is **testing**. The codename is `a2corelte`, the architecture is
`aarch64` and the device package is `device-samsung-exynos7`.

For an initial headless test, use the `exynos7870` kernel option. The port
reports working Wi-Fi with this kernel and broken Wi-Fi with generic kernels.
USB networking can stall. This build includes a fuel gauge and limited
charger control. Long-term charging and thermal behavior remain unverified.

### USB charging test

On 2026-12-26 the phone stayed on Wi-Fi while the same USB power source
was disconnected and reconnected. The battery supplied 154 mA on
average while unplugged and received 252 mA on average during the
66 seconds after reconnection. The gauge fell from 100% to 99%
while unplugged and returned to 100% after reconnecting. Voltage rose
from about 4.22 V to 4.34 V. The test did not establish charge cutoff
or suitability for unattended operation.

On this 6.15 build the S2MU005 driver exposes the signed current register
without negating it. A negative `current_now` means **charging** and
a positive value means **discharging**. This was confirmed by unplugging
the cable. The [upstream driver](https://github.com/torvalds/linux/blob/master/drivers/power/supply/s2mu005-battery.c)
negates the register. Check the sign again after changing kernels.
Read the values over SSH from `/sys/class/power_supply/s2mu005-fg/`.
Current is in microamps, voltage in microvolts and temperature in
tenths of a degree Celsius.

See the [release 10 fuel gauge investigation](kernel/gauge/README.md) for
the stock profile comparison and read-only diagnostic tools.

### Hardware charge control

Both device trees in the SM-A260F A260FXXSEAUJ2 stock boot image place
the interface PMIC at address `0x3d` on I²C4 (`13870000`). Its fuel gauge
is a separate client at `0x3b` on I²C0. The extracted Samsung kernel config
sets `CONFIG_S2MU005_EVT4_DISABLE_BUCK_MODE=y`. See Samsung's
[mode switch](https://github.com/FlominatorGD/android_kernel_samsung_exynos7870/blob/9c0fd37c2512e1e732d8d40cfb22ed2d84041c9d/drivers/battery_v2/s2mu005_charger.c#L264-L326)
and the [upstream register definitions](https://github.com/torvalds/linux/blob/master/include/linux/mfd/samsung/s2mu005.h).

The [board module](kernel/charger/a2core_i2c4.c) registers the unused I²C4
controller and this single client on the pinned device tree. The
[driver](kernel/charger/a2core_charger.c) accepts ID `0x04` and only switches
CTRL0 between the observed `0x12` and `0x10`. It leaves USB negotiation,
watchdogs, voltage limits and current settings alone. It never selects OTG
or buck-only operation. A powered test on 2026-12-27 measured about 122 mA
into the battery before pausing, 113 mA out after pausing, and 81 mA in
after restoring the original mode. This test verified both transitions near
full charge. The boundary tests use synthetic readings.

Run the policy tests on the build host with a native C compiler.

```sh
gcc -std=c11 -Wall -Wextra -Werror tests/test_charger.c -o artifacts/test-charger
artifacts/test-charger
```

## Build the server kernel

The [Nura 6.15-r6 sources](https://gitlab.nura.eco/nura/pmaports/-/blob/1c42a1c1de98a0f5261f3084bd9346a23cb97a33/device/testing/linux-postmarketos-exynos7870/APKBUILD)
supply the board configuration and patches. The legacy 6.15 kernel has left
[upstream maintenance](https://www.kernel.org/category/releases.html).

Releases 9 and 10 default to [Linux 6.18 LTS](MAINTENANCE.md#linux-618-lts). Their kernel
and module artifacts are separate from the release 8 build.

Run from the project directory on a Linux development machine with Bash,
GNU Make, Clang/LLVM and LLD, C development headers, OpenSSL and libelf
development files, bc, bison, flex, m4, Perl, Python 3, pkg-config, patch,
curl, tar, gzip, zstd, kmod, util-linux and device-tree-compiler.
The build runs as a normal user. It does not use USB or install anything on
the host. On this laptop the extra tools live in a local cache. In a fresh
shell, set up the paths and start the build as follows.

```sh
source "$HOME/.cache/mobile-linux/a2-build/tools/env"
JOBS=7 ./scripts/build-kernel
```

On a machine where the tools are on PATH, omit the first line. The script
verifies source checksums, applies the A2 Core USB, fuel gauge, touchscreen
and SDIO patches, then merges [the server settings](kernel/a2core-server.config).
It leaves out KVM and its optional patch. The 6.15 profile also includes the
[upstream fix for the Clang 21 KSM warning](https://github.com/torvalds/linux/commit/153ad566724fe6f57b14f66e9726d295d22e576d).
The build packages the charger and [TD4101 backlight](kernel/backlight/a2core_backlight.c)
modules in the kernel's updates directory. Rebuild the kernel bundle before
assembling a new image if any module changes.

The default output directory is `artifacts/6.18.71-a2core-server/`. It contains the
uncompressed ARM64 `Image`, A2 Core DTB, `modules.tar` with modules under
`usr/lib/modules/`, `System.map`, final config, kernel release and SHA-256
manifest. These are inputs for image assembly. Do not flash them individually.

### Boot test without a phone

Use QEMU's ARM `virt` board, a static AArch64 BusyBox binary, cpio and the
signed wireless regulatory database. The test
uses its own disposable initramfs with no networking or saved credentials.
It checks the release, loads the Broadcom Wi-Fi, zram and WireGuard modules
with their dependencies, and activates compressed swap. It cannot test
Samsung boot firmware, the phone's DTB, actual Wi-Fi association or charging.

```sh
tools="$HOME/.cache/mobile-linux/a2-build/test-tools"
PATH="$tools/usr/bin:$PATH" REGDB_DIR="$tools/lib/firmware" \
    BUSYBOX_ARM64="$tools/initrd/usr/bin/busybox" ./scripts/test-kernel
```

## Phone status screen

The A2 Core boots to a read-only dashboard on the 540 × 960 panel.
Early kernel messages remain visible until systemd starts
`a2core-screen.service`. The service takes over tty1 and restores the
text console when stopped. It does not require a network connection.
The private installation uses `UTC` for this service.
The reusable image follows the time zone selected in Wi-Fi setup and
synchronizes the clock through systemd-timesyncd.

Build on the laptop with Python 3, Pillow, Ubuntu Sans variable,
native GCC and an AArch64 cross compiler with static libc and libm.
The local cross compiler uses the extracted arm64 cross development
packages in `~/.cache/mobile-linux/a2-boot/tools`.

```sh
source "$HOME/.cache/mobile-linux/a2-boot/env"
./scripts/build-screen
./scripts/install-screen PHONE_IP
```

Replace `PHONE_IP` with the current Wi-Fi address. The installer uses
the pinned SSH connection and restarts just the display service.
The build writes six example renders and the ARM64 executable to
`artifacts/screen/`. Running `scripts/build-rootfs` after building the
screen includes it in future images. The service skips machines without
`/dev/fb0`.

The dashboard listens to the phone's built-in GPIO buttons and touchscreen.

| Control | Action |
| --- | --- |
| Press and release Power briefly | Switch the backlight and dashboard off or on. The server stays online. |
| Tap the screen | Restore the dashboard at the selected brightness. |
| Press Volume Up or Volume Down | Adjust the awake brightness and show a brief indicator. |
| Hold Power for three seconds | Request an orderly Linux shutdown. Release during the countdown to cancel. |

Release Power when “Shutting down...” appears. The dashboard checks the
live key state at three seconds. Only a successful exit with status 42
prompts the service's privileged stop hook to call `systemctl poweroff`.
Normal service stops and restarts leave the server running. The base image
sets `HandlePowerKey=ignore` in logind, so there is no competing action.

After 30 seconds without input, the dashboard lowers the physical
backlight to 4 on the panel's 0–255 scale. The awake level defaults to
76 and is adjustable from 12 to 180. The percentage indicator uses 180
as the maximum. The service saves changes in
`/var/lib/a2core-screen/brightness` across restarts.
The timer uses a monotonic clock and resets when setup
instructions change. The service opens the Synaptics TD4101 via the
input group and stays bright if the touchscreen is unavailable.

The service loads `a2core_backlight` and grants the video group write
access to its brightness setting. Check the last completed command with
`cat /sys/class/backlight/a2core/actual_brightness`. This reports the
panel setting, not measured luminance. Stopping the service restores
the default console brightness. If hardware control is unavailable, the dashboard
falls back to dimming the pixels, which leaves the backlight powered.

This out-of-tree module is specific to the SM-A260F's bootloader-initialized
simple framebuffer on the 6.15 and 6.18 board builds. It reserves the Exynos7870 DSIM
register range and sends only the TD4101 brightness command. It leaves
display timing, reset, clocks and panel power under bootloader control.
Remove it when migrating to native Exynos DRM. The driver refuses the
native DSI device tree. Loading an external module sets the kernel's
out-of-tree taint flag.

The command format follows the [A2 Core panel driver](https://github.com/FlominatorGD/android_kernel_samsung_exynos7870/blob/9c0fd37c2512e1e732d8d40cfb22ed2d84041c9d/drivers/video/fbdev/exynos/decon_7870/panels/td4101_a2corelte_lcd_ctrl.c)
and the [Exynos7870 DSIM register definitions](https://github.com/FlominatorGD/android_kernel_samsung_exynos7870/blob/9c0fd37c2512e1e732d8d40cfb22ed2d84041c9d/drivers/video/fbdev/exynos/decon_7870/regs-dsim.h).

The renderer reads system metrics every five seconds (every 15 seconds
on the dimmed operational dashboard) and writes the framebuffer only
when the image changes. It checks wlan0 and the local
TCP port 22 listener. It reads the active SSID from NetworkManager's
cache on connection and every 30 seconds thereafter. The font covers
printable ASCII and the degree symbol. Other characters display as
question marks. Charging reflects net battery current on this specific
kernel with a 20 mA idle band.

Inspect or disable the screen from an SSH session on the phone.

```sh
systemctl status a2core-screen
doas journalctl -b -k
doas systemctl disable --now a2core-screen
# To turn it back on
doas systemctl enable --now a2core-screen
```

## Build the private ARM64 filesystem

The server uses Nura 26.12 systemd packages and Alpine 3.25 on a 1 GiB
ext4 volume labelled `pmOS_root`. It includes the phone kernel, A2 Core
device tree, modules, firmware, OpenSSH, NetworkManager, wpa_supplicant,
zram and a shell. Compressed swap is sized at half the available RAM.
There is no desktop or local console login.

On the development laptop, after building the kernel, run the following
from the project directory. Reuse an existing Wi-Fi overlay by skipping
the second command. Replace the example profile name with an authorized
saved WPA2 Personal connection.

```sh
source "$HOME/.cache/mobile-linux/a2-build/tools/env"
./scripts/prepare-wifi "saved connection name"
./scripts/prepare-rootfs
./scripts/build-rootfs
./scripts/test-rootfs
```

The build uses the local QEMU and static AArch64 BusyBox paths from the
kernel test, plus cpio, e2fsprogs, OpenSSH tools, Git and OpenSSL.
`prepare-rootfs` verifies the APK bootstrap tools, fetches the ARM64
[package list](rootfs/packages) and builds a separate QEMU kernel with
VirtIO disk, network and entropy devices. The QEMU kernel stays on the
laptop. The packaged phone kernel is unchanged.

`build-rootfs` installs packages from signed repository indexes in an
offline ARM64 VM. It checks the filesystem before replacing the local
image. The checksum is in `a2core.ext4.sha256` alongside the image.
`test-rootfs` compares the installed files with the build inputs, then boots
a temporary snapshot with a restricted virtual network and an SSH port on
laptop loopback. It logs in with the dedicated key, checks the effective SSH
settings, loads the Broadcom driver and checks network services, the Wi-Fi
profile and compressed swap. The hardware checks below cover the actual
radio and Samsung boot chain.

### Access and credentials

The image and key material live outside the repository in
`~/.local/share/mobile-linux/private/`. Treat the unencrypted
`a2core.ext4` and `wifi-overlay.tar` as credentials. Keep both private.
The NetworkManager keyfile is root-owned with mode 0600, uses 2.4 GHz
WPA2 and DHCP, and retries indefinitely without a user login. The
derived WPA2 key grants network access. The original passphrase is not
needed on the phone.

The builder generates a dedicated Ed25519 client key with no passphrase,
a separate host key and a pinned known-hosts entry. It reuses these for
rebuilds of this phone. Protect the private directory and do not clone
the image to other devices. The client private key stays on the laptop.
Only the private account `a2admin` can log in over SSH with its key. It can
run administrative commands with `doas` without a password.

After the phone boots Linux, look up the hostname `a2core` in the router's
DHCP leases. Use the actual address in place of `PHONE_IP`.

```sh
./scripts/connect PHONE_IP
```

Test the profile generator with synthetic data using
`python3 -B -m unittest discover -s tests -v`. On hardware, check remote
access with the screen off and reconnection after an access point restart.

## Compile only the device tree

This host-only check builds the binary hardware description independently.
It verifies both archive checksums and reads back the model and compatible
strings. The output is one kernel component. **Do not flash it.**

On Linux with Bash, GNU coreutils, curl, tar, cpp and device-tree-compiler,
run the following command. The first run downloads about 234 MiB and caches
the archives under `$XDG_CACHE_HOME` or `~/.cache`.

```sh
./scripts/build-a2core-dtb
```

On the development laptop, the tools were unpacked locally. Use
`PATH="$HOME/.cache/mobile-linux/a2-build/usr/bin:$PATH" ./scripts/build-a2core-dtb`.

## Build U-Boot and the microSD image

The boot path starts with Samsung S-BOOT. It loads the Exynos U-Boot
image from Android BOOT. U-Boot's EFI boot manager reads the microSD
card, runs systemd-boot and starts the ARM64 kernel with the A2 Core DTB.
Linux mounts the ext4 partition by its GPT partition UUID. The required
storage and ext4 drivers are built into the kernel.

After building the kernel and private root filesystem, run these commands
on the development laptop. They only write regular files on the laptop.

```sh
source "$HOME/.cache/mobile-linux/a2-boot/env"
./scripts/build-uboot
./scripts/build-efi
./scripts/test-rootfs --efi
```

The local environment selects GCC 15, AArch64 cross tools, mtools and
device-tree-compiler. With tools installed system-wide, omit the first
line. Building also requires GNU make, bison, flex, Python 3, OpenSSL,
GnuTLS and libfdt development files, dosfstools, sgdisk, and the APK
tools and trusted keys from `prepare-rootfs`. The VM uses the same QEMU
and virtual kernel as the filesystem test.

`build-uboot` pins U-Boot v2026.10 and the two host packaging tools by
commit and SHA-256. It follows the upstream
[Exynos mobile build](https://docs.u-boot.org/en/latest/board/samsung/exynos-mobile.html)
and [Exynos 7870 packaging](https://docs.u-boot.org/en/latest/board/samsung/exynos-mobile/exynos7870.html)
instructions. It verifies the embedded binary and DTBH device table,
including the chip and hardware revision range. The ARM64 systemd-boot
262.2 binary comes from a verified Alpine package.

| File | Purpose |
| --- | --- |
| `artifacts/boot-a2corelte/u-boot-a2corelte.img` | Samsung secondary bootloader for the SM-A260F |
| `artifacts/boot-a2corelte/BOOTAA64.EFI` | ARM64 systemd-boot fallback loader |
| `~/.local/share/mobile-linux/private/a2core-sd.img` | Full 1154 MiB GPT microSD image, including credentials |
| `~/.local/share/mobile-linux/private/a2core-esp.img` | Standalone 128 MiB FAT32 copy of partition 1 |
| `~/.local/share/mobile-linux/private/a2core-sd.sha256` | Checksums of both private images |

Partition 2 holds the 1 GiB filesystem. Each rebuild generates a fresh
partition UUID and writes it into the matching EFI entry. Keep these
partitions together. Rebuild the SD image after changing the kernel, DTB,
loader or filesystem. The full disk image contains the Wi-Fi credential
and SSH host private key. Keep it private.

The EFI test uses a disposable copy of the disk. It substitutes a VirtIO
kernel and a tagged virtual device tree, then boots through QEMU's build
of U-Boot with `bootefi bootmgr`. The tag confirms that the EFI loader
passed the DTB from the card to Linux. The test checks EFI runtime state,
root selection, SSH login and network services. It cannot validate Samsung
S-BOOT, physical card detection, Wi-Fi reception or charging.

## Build and test the internal USERDATA image

The connected SM-A260F reported BOOT at partition 10 (32 MiB) and
USERDATA at partition 26 (5,677,056 KiB). This build targets **only
USERDATA**. Writing it to the whole eMMC would destroy the Samsung
partition table. Installing it on USERDATA erases Android user data.
U-Boot still belongs in BOOT separately.

After building the phone kernel, root filesystem and U-Boot, run these
local build and test commands. They do not contact the phone.

```sh
source "$HOME/.cache/mobile-linux/a2-boot/env"
./scripts/build-internal-test-uboot
./scripts/build-efi --internal
./scripts/pack-userdata
./scripts/test-rootfs --internal
./scripts/test-rootfs --internal-reject
```

The builder expands a private copy of the root filesystem using
`resize2fs`. Inside USERDATA, a nested GPT contains a 128 MiB EFI
partition and a 5,414 MiB ext4 partition. The small remaining space
holds alignment padding and partition tables. The microSD build and
original filesystem are preserved.

The EFI entry loads a BusyBox [initramfs](rootfs/internal-init).
It checks the outer partition name, number and capacity, then maps
it with a loop device and scans the inner GPT. It verifies the inner
partition name, start, size and ext4 UUID before mounting it read-write
and switching to systemd. These checks catch layout mistakes. They do
not authenticate the contents.

Keep the following files under `~/.local/share/mobile-linux/private/`.
The raw and sparse images both contain the Wi-Fi key and SSH host key.

| File | Purpose |
| --- | --- |
| `a2core-userdata.img` | Raw 5,544 MiB USERDATA payload |
| `a2core-userdata-esp.img` | Standalone EFI partition for inspection |
| `a2core-userdata.simg` | Android sparse transport copy of the same payload |
| `a2core-userdata.sha256` and `a2core-userdata.simg.sha256` | Checksums |

Repack after every internal rebuild. The packaging script uses Android
`img2simg` and `simg2img` and compares the expanded bytes with the raw
image. The U-Boot build has a 112 MiB download buffer. Any later transfer
must respect the size reported by the actual bootloader.

The test constructs an 8 GiB virtual disk with BOOT and USERDATA at
the observed partition numbers. The outer start sectors are synthetic.
A QEMU-only U-Boot maps USERDATA via `blkmap` and starts the EFI boot
manager. The test uses a virtual kernel and DTB, checks the root mount
and backing device over SSH, and verifies services. A second test changes
the filesystem UUID on a disposable copy and expects shutdown before
mounting. Neither test exercises Samsung's physical storage controller
or the real bootloader's automatic partition selection.

## Stock recovery files

The matching SM-A260F Android 8.1.0 recovery set is stored outside Git
in `~/.local/share/mobile-linux/recovery/SM-A260F/A260FXXSEAUJ2/`.
Read `RECOVERY.md` there before using it. Run `./scripts/verify-stock`
for offline integrity checks with Python 3, sha256sum and lz4.

The mirror ZIP included an extra shortcut and its checksum differed from
the catalog. Only the five Odin files and the extracted stock boot and
recovery images were retained as firmware. All five component checksums
passed. The build fingerprint, kernel version and 13 sampled files
matched the connected phone. Manufacturer authenticity and physical
restore remain unverified. Back up personal files separately.

## Verify the phone before installation

On 2026-12-26 Heimdall 2.1.0 completed a Download Mode session with
this SM-A260F over USB (04e8:685d). It read the PIT and rebooted the
phone. Android reported a completed boot with the same model, build,
partition names and sizes. No partitions were written.

The original device PIT, stock reference, Android measurements, log,
checksums and comparison are under
`~/.local/share/mobile-linux/recovery/SM-A260F/A260FXXSEAUJ2/device-pit/`.
Run `./scripts/verify-device-pit` to compare the saved files with the
current local images offline. The header and all 31 entries match.
The signing trailers carry different build tags, and the device copy
includes 3,544 additional zero bytes. Keep the device copy for reference.
There is no layout discrepancy requiring repartitioning.

| Partition | ID | First sector (512 bytes) | Capacity |
| --- | ---: | ---: | ---: |
| BOOT | 10 | 124928 | 32 MiB |
| RECOVERY | 11 | 190464 | 38 MiB |
| SYSTEM | 18 | 475136 | 1344 MiB |
| USERDATA | 26 | 3903488 | 5544 MiB |

The PIT marks USERDATA as variable length. Its capacity comes from
Android's block device measurements. Download Mode detection and size
checks cannot establish whether Samsung will accept U-Boot or whether
U-Boot can access this handset's eMMC.

Recheck the boot state before installation. Keep the IMEI and serial number private.

For more detail, connect one running Samsung phone to Linux with a USB data
cable. If [USB debugging](https://developer.android.com/tools/adb#Enabling)
is enabled and authorized for this computer, run the following with Android
Platform Tools on your path.

```sh
./scripts/identify-phone
```

Set `ADB` to the executable path if needed. The script reads selected device
properties and the kernel release. Missing values appear as `unknown`.
The current boot lock state alone cannot establish whether unlocking is possible.

## First hardware boot

On 2026-12-26 Heimdall uploaded the 731,136-byte U-Boot image to BOOT
only. The phone entered U-Boot 2026.10. Fastboot identified
`samsung-a2corelte` on `exynos7870` and reported 32 MiB BOOT, 38 MiB
RECOVERY and 5,813,305,344 bytes USERDATA. All three match Android's
previous measurements. The USB transfer limit is 112 MiB. The flash log,
image digest and Fastboot responses are saved under
`~/.local/share/mobile-linux/recovery/SM-A260F/A260FXXSEAUJ2/boot-flash/`.

The subsequent Linux installation replaced Android user data on USERDATA.
RECOVERY and SYSTEM were left intact. After a 32 MiB RAM transfer failed,
a USB reset and 32 successful 16 MiB RAM transfers preceded the write.
Fastboot sent 14 sparse chunks. The host lost the last write response,
which was recovered as `OKAY` on the same USB endpoint. The device also
reported the final write. Allow enough time for sparse fills to complete.
USB reliability remains a concern for future flashing.

The phone booted `6.15.0-a2core-server`, joined Wi-Fi and accepted a
pinned SSH login. The live ext4 root was mounted read-write from
`/dev/loop0p2` backed by `/dev/mmcblk0p26`. The primary and backup GPT
sectors inside USERDATA matched the original disk image. A write and
subsequent read across two SSH sessions passed. The installation logs
are in `~/.local/share/mobile-linux/recovery/SM-A260F/A260FXXSEAUJ2/linux-install/`.

The Exynos 7 port uses U-Boot in the Android boot partition even with the Linux
filesystem on microSD. The port warns that `pmbootstrap flasher flash_kernel`
would overwrite U-Boot and prevent booting.

Unlocking can erase data and a custom kernel can permanently
trip the [Samsung Knox Warranty Bit](https://docs.samsungknox.com/admin/fundamentals/kbas/kba-360039680233/).
