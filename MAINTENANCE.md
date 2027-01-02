# Maintaining the SM-A260F server

The regular installer uses a single 5,414 MiB root. The test phone now uses
the separate **experimental A/B installer** with two roots. Both fresh installers
erase USERDATA. Neither an in-place conversion nor an automatic reflash is
implemented. Keep matching Samsung recovery firmware and an off-device backup.
A backup should include application data and configuration, SSH keys, Wi-Fi
profiles, hostname, console credentials, certificate and private key. Protect
it like a password. Test restoration on a spare phone before migrating.

## Security and patch review

On the phone, run the following in the enrolled terminal or over SSH.

```sh
doas a2core-security
doas systemctl list-timers a2core-security.timer
doas journalctl -b -u a2core-security.service
```

The local report checks the installed firewall against the selected profile,
listeners on port 5355, effective SSH policy and, on the LAN, the certificate
actually served. It also lists other listeners for review. With Wi-Fi down,
the LAN checks are deferred. The timer runs after five minutes and then every
12 hours. With fewer than 14 days left, it renews the self-signed 180-day LAN
certificate under the existing key and gracefully reloads nginx. Verify the
new fingerprint on the display before accepting or pinning a replacement.
The timer does not install packages or restart the phone.

The inet firewall loads before NetworkManager and sshd. It drops unsolicited
input and forwarding by default. The saved Wi-Fi profile opens TCP 22 and 443
to the connected IPv4 subnet, plus local mDNS. The setup profile opens the
DHCP server and TCP 443 at 10.42.0.1, with SSH unavailable. Loopback, return
traffic, DHCP client and ICMP control traffic are allowed. Keep the device on
a trusted network. Do not port-forward it. Standalone nginx, dnsmasq, ttyd,
nftables and rtkit units are masked. The project manages the first four
directly. LLMNR and SSH forwarding are disabled. The enrolled operator has
passwordless administrator access. Remove lost keys from authorized_keys,
change the console login and terminate existing sessions if access is lost.

Run these checks on the prepared Linux build machine, weekly and after
important advisories. Substitute a pinned SSH host for the developer alias.

```sh
scripts/check-updates a2core-dev
scripts/security-audit --phone a2core-dev
scripts/security-audit --inventory artifacts/generic/packages.json
```

The first compares installed metadata against fresh signed indexes in a
temporary directory and simulates dependency resolution. The audit compares
source package versions, including subpackages, against the
[Alpine published fixes](https://secdb.alpinelinux.org/v3.25/) for main and
community. It downloads the feeds over HTTPS without uploading the inventory.
Review flagged versions and downstream backports. Missing advisories, locally
built software, other distributions, unpatched issues and firmware need
independent review. The current 177 packages matched the indexes on
2026-12-27. Six optional service and Python packages appeared in the
simulation and were left out. Offline APK checksum pins were removed so
dependency resolution can select future fixes.

**Kernel maintenance.** Releases 9 and 10 use Linux 6.18 LTS. Older installations need attention because [Linux 6.15 is end of life](https://lkml.iu.edu/2508.2/06630.html).
The custom Exynos kernel, its modules, Broadcom firmware, U-Boot, EFI loader,
dashboard and embedded web assets need their own release review. Track
[maintained kernel releases](https://www.kernel.org/releases.html) for updates.
Check Wi-Fi, eMMC, power, battery readings, charging thresholds, shutdown,
touch input, buttons and display on hardware before promoting a port.

## Linux 6.18 LTS

The release 10 profile pins [Linux 6.18.71](https://cdn.kernel.org/pub/linux/kernel/v6.x/)
and its SHA-512 digest. This is the default for new builds.
Use the same toolchain and ARM64 BusyBox as in the kernel build guide, plus xz.

```sh
export A2CORE_KERNEL=6.18
scripts/build-kernel
scripts/test-kernel
```

The LTS output lives under `artifacts/6.18.71-a2core-server/`. The profile uses
upstream USB support, the pinned Exynos trees and the fuel gauge, touchscreen
and SDIO patches. It enables the Samsung PMIC I²C driver, RTC and regulators.
The virtual boot tests the packaged kernel and modules. QEMU uses a virtual
device tree, so it cannot exercise the Exynos hardware.

For a later image build keep the variable exported through `scripts/prepare-rootfs`,
`scripts/build-generic --containers`, the VM checks and `scripts/build-ab`.
Rebuilding the generic image replaces the shared `artifacts/generic` output.
The A/B builder compares the kernel in the root with the selected Image.
Use `export A2CORE_KERNEL=6.15` to build the legacy profile. Rebuild the generic
root for that profile before packaging it again.

### Release 12 gauge module

The A/B builder compiles the gauge module for the pinned 6.18 board.
Keep the kernel LLVM tools in PATH. Run `scripts/build-kernel` before
`scripts/prepare-rootfs` so the build cache has the board symbol list.
For an existing verified build, `A2CORE_BOARD_OUT` may point to a prepared
board output directory with the exact configuration and Module.symvers.
The QEMU configuration is rejected. The VM checks that the hardware-only
service stays inactive. Use a real phone to confirm the [charge cycle](kernel/gauge/README.md).
The single-root installer has no automatic gauge switching.

### Release 10 board changes

Keep the signed release 9 bundle intact. A new build uses a separate
`lts618-board` source cache. Rebuild the kernel, VM kernel and generic
filesystem together. The release number shown by the dashboard identifies
the installed image even when two builds share a kernel version.

* The A2 Core GPU now references the always-on BUCK2 supply. Samsung's
  [Exynos7870 GPU driver](https://github.com/FlominatorGD/android_kernel_samsung_exynos7870/blob/9c0fd37c2512e1e732d8d40cfb22ed2d84041c9d/drivers/gpu/arm/t83x/r21p0/platform/exynos/gpu_exynos7870.c#L526)
  requests that rail. The change adds no voltage or frequency table.
* The board has no CLKOUT provider in its PMU node. The 6.18 profile
  excludes the unsupported clock-output driver and retains the PMU, RTC
  and reboot support.
* The pin controller consumes the wake interrupt leaf itself. The board
  patch clears its firmware links after installing the chained interrupt
  handler. The kernel test checks that the leaf still references only the
  GIC at SPI 16. Keep device link handling enabled elsewhere.
* The BCM43430 revision 2 firmware with ID `01-545bd30a` failed to read
  `arp_hostip` on the phone. This board and firmware pairing uses Linux
  for IPv4 ARP and retains the normal IPv6 offload policy. The separate
  firmware fallback to a random MAC still prevents duplicate addresses.
* The [charger policy](generic/README.md#charge-limit) and phone trial
  health check now expect 80% start (exclusive) and 98% stop (inclusive).
  Release 9 retains its original 75% and 80% thresholds.

On the next hardware trial, inspect `doas dmesg` for the four original
errors and any new ones. Verify display, touch, Power and volume keys,
Wi-Fi reconnect, LAN reachability and setup hotspot operation. Check the
charger thresholds, observe the hold at 98% and check that the battery
starts gaining charge after dropping below 80% with USB connected.
An unplugged discharge tests the low-battery watchdog separately.

## Producing patches

Use the build environment in the repository’s `BUILD.md` with the ARM64 test kernel,
U-Boot, QEMU, mtools and Python test dependencies prepared. Keep the last
known good kits elsewhere. Build commands replace local generic artifacts.
Run one build at a time.

```sh
scripts/build-patch
scripts/package-installer
```

Use the [same build profile](BUILD.md#build-profiles) as the deployed
image for each patch. New updaters compare the signed feature selection
with `/etc/a2core-features.json` before staging the inactive slot.

For the release 7 profile, use `scripts/build-patch --containers`. This
also tests the rootless workload on an A/B guest. A plain build leaves out
Podman. See the [container guide](containers/README.md) for storage and
identity requirements when switching slots.

The patch build uses a fresh temporary cache for signed indexes and base
packages, builds the generic image, checks it for personal data, compares
the package inventory with published fixes, then runs the internal, radio,
boot counter and signed A/B VM tests. Review the inventory diff and
hardware-specific changes before signing. The regular kit only supports
fresh installations. Avoid unattended apk upgrades, which can change service
activation and do not replace this kernel.

## A/B releases and rollback

The layout inside 5,544 MiB USERDATA reserves 2 MiB for GPT and alignment,
128 MiB for the shared EFI loader and separate per-slot boot files, 1,024 MiB
each for root A and B, and 3,366 MiB for state. The first boot uses A. B is
empty until an update. The original Samsung partition table and BOOT are
outside the updater. Installing the A/B kit on a single-root phone destroys
the single-root installation. There is no remote migration step.

For an initial development image only, use a new version and the image flag.

```sh
scripts/build-ab 2 --image
scripts/package-installer --ab
```

The build creates a dedicated Ed25519 key at
`~/.local/share/mobile-linux/signing/release.pem` if needed for the first
image. It is unencrypted, mode 0600, outside the project. Securely back it up
offline. Only the public key goes on the phone. All devices using this build
trust the same key. Keep the release directory and public key. Use a separate
protected signing environment before distributing beyond development. Loss
or compromise of the key requires a trusted recovery path. There is no key
rotation, hardware anti-rollback, secure boot or protection from an existing
root compromise. A release signature authenticates update files, not the
installer download or subsequent edits to a writable root.

After a reviewed patch build, choose an integer greater than every release
already staged on the target. Sign once and transfer the six files in the
release directory over authenticated SSH. For example, for release 8 on an
already installed **A/B** phone with an enrolled operator key, use the following.

```sh
scripts/build-ab 8
ssh PHONE 'mkdir -m 700 ~/release-8'
tar -C artifacts/ab/release-8 -cf - . | ssh PHONE 'tar -C ~/release-8 -xf -'
```

On that phone, save work and leave USB power connected.

```sh
doas a2core-update status
doas a2core-update verify ~/release-8
doas a2core-update install ~/release-8
doas a2core-update status
```

Verification and installation both copy a private snapshot to state and
check the signature, target, layout, version, file hashes, expanded root
length and digest. Allow room for the upload and a second copy on state.
Installation requires external power, at least 30% battery and normal battery
status on the SM-A260F. It removes the inactive entry, writes only that root
and its boot files, compares readback, records the version ceiling and
publishes a two-attempt entry last. Do not disconnect power during a write.
The shared FAT filesystem can still be damaged by power loss. A failed stage
can consume a version or remove the old fallback. Re-check status before
retrying. The uploaded directory can be deleted once staging has succeeded.

Reboot deliberately with `doas systemctl reboot`. Check
`doas journalctl -b -u a2core-assess.service` and `doas a2core-update status`
after reconnecting. The assessment timer starts around 75 seconds after
boot. A healthy trial must have the right root, mounted state, identity,
firewall, network, battery monitoring, dashboard and charger, plus working
LAN services or a working HTTPS setup hotspot. A healthy trial loses its
counter. If the checks keep failing for five minutes the service requests a
reboot. [systemd-boot counts attempts](https://systemd.io/AUTOMATIC_BOOT_ASSESSMENT/).
After two unconfirmed boots the next boot selects the previous accepted
entry. A hard hang or failure before the service runs may require manual
power cycling. There is no verified hardware watchdog. A damaged shared ESP,
state or loader requires separate recovery.

To cancel a pending trial while still on the old release or request a return
to an accepted fallback, run `doas a2core-update rollback`. Read its output.
If it selects a fallback, reboot before running another updater command.
A previously staged version cannot be installed again through this updater.
Issue a higher signed version for a corrected build.

The selected root supplies executables, units and service configuration.
State carries operator home and SSH authorization, /srv, machine ID, hostname,
SSH host key, HTTPS key and login, Wi-Fi profiles, timezone and screen data.
Store application data in /srv. Other root changes, including manual package
installs and edits under /etc, are per-slot. Rollback does not undo database
writes, credential changes or schema migrations. Both versions must support
the same state layout. Back up before changing it.

## GitHub Releases

Starting with A/B release 11, the enrolled console checks
[GitHub Releases](https://github.com/donovanm21/a2core/releases) directly.
The phone needs internet access and a correct clock. No GitHub token,
laptop or private certificate is required. Opening Maintenance contacts
GitHub from the phone, which exposes its public IP to the download hosts.
The console sends no device credentials or inventory.

The updater resolves the latest published release to a numeric `vN` tag,
fetches its manifest and signature, and checks the installed Ed25519 key,
device, layout and signed version. The release link opens the notes.
The phone checks the offer again before downloading any payload. If it
changed, check again and review the new offer. A download uses the same
tag for all files and verifies the payloads before writing. The version
ceiling still applies after rollback. A newer local build can be ahead of
the latest public release.

Open **Maintenance → System updates**. Opening the page checks the signed
manifest. **Check for updates** repeats the check. Connect USB power and
keep at least 30% battery. Both actions replace the inactive slot, including
any older fallback there. Review the slot and version in the confirmation.

* **Download** verifies and stages the release for the next boot. Current
  sessions continue. When ready, reboot from the terminal.
* **Download + upgrade** stages the same release and requests an immediate
  reboot only after successful readback. Save work first.

The server continues the job if the tab closes. Keep the selected source
reachable until the transfer completes. The phone needs room for two compressed copies
plus 64 MiB of headroom. For diagnostics use `doas a2core-update status`
and `doas journalctl -b -u a2core-pull.service`. If a connection drops,
check the slot entries before retrying. The same acceptance, rollback and
version restrictions described above apply.

## Private HTTPS feed

Releases 8 through 10 need this feed or a [manual signed update](#ab-releases-and-rollback)
to get direct GitHub support. Release 7 needs a manual update. Single-root
installations have no inactive slot. Enroll the web login before using
Maintenance. No private feed settings are included in the reusable image.

On release 11 and later, if both configuration files are present, select
**Private HTTPS feed** in System updates to check a local build. The choice
lasts for the open page. Reloading starts with GitHub. A failed GitHub
check never silently switches sources.

To mirror a published release, follow the [release guide](RELEASES.md)
to fetch and verify the signed assets. On the laptop, select a reviewed
signed release directory, the laptop's LAN
IPv4 address and the phone's current IPv4 address. With these example values
the server permits only 192.168.1.42. Keep the process running during updates.

```sh
scripts/serve-updates artifacts/ab/release-10 --bind 192.168.1.10 --allow 192.168.1.42
```

The helper serves exactly one release as the latest. It exposes only the
manifest, signature and four payloads. Stop it with Ctrl+C and restart it
with a newer directory to change the offer. Keep the directory immutable.
The first run creates a separate one-year TLS certificate and key per laptop
address. Keep `server.key` and the release signing key on the laptop.

In a second terminal, use the printed directory and a verified SSH host alias
for the phone. Copy **only** the two public configuration files. These settings
persist in shared state across A/B upgrades. Reconfigure if the laptop address
or certificate changes. The phone clock must be correct for TLS.

```sh
cd ~/.local/share/mobile-linux/feed/192.168.1.10
ssh PHONE 'doas -n mkdir -p -m 700 /state/updates'
ssh PHONE 'doas -n tee /state/updates/ca.pem >/dev/null' < ca.pem
ssh PHONE 'doas -n tee /state/updates/url >/dev/null' < url
```

For isolated tests use `scripts/test-ab --pull` and
`A2CORE_PULL_ACTION=upgrade scripts/test-ab --pull`. These require socat,
the console browser test dependencies and `A2CORE_TEST_BROWSER`. Each test
uses a disposable signing key, a private feed and a GitHub redirect fixture
on loopback. Only the isolated guest receives the test CA and host mappings.

For a cross-kernel test, copy the release 8 generic image directory before
building the release 9 root. Use the saved directory for the initial boot and
rollback. Both kernel profiles need their own prepared `Image.virt`.

```sh
A2CORE_KERNEL=6.18 A2CORE_TEST_FROM_KERNEL=6.15 \
    A2CORE_TEST_FROM_ROOT=/path/to/saved/generic \
    A2CORE_PULL_ACTION=upgrade scripts/test-ab --pull
```

For the 9 to 10 transition both builds report the same kernel version.
Set `A2CORE_TEST_FROM_TREE` to a trusted export of the archived private tag `v9` containing
the release 9 kernel artifacts under `artifacts/6.18.71-a2core-server/`
and its verified boot files under `artifacts/boot-a2corelte/`.
Set `A2CORE_TEST_FROM_ROOT` to its saved generic image directory and use
`6.18` for both profiles. The older builder uses its own updater, dashboard
and VM kernel for the initial boot and rollback.

The test checks the running kernel after each boot. Its disposable versions
1 and 2 are independent of the production release counter.

## Test boundaries

`scripts/test-rollback` exercises failed counters and fallback with two tiny
roots. `scripts/test-ab` uses two full ARM64 builds, disposable keys, virtio
networking, a synthetic USERDATA and a simulated board. The virtual target
skips hardware-only checks. `tests/check_ab_artifact.py` verifies the actual
installer transport, loader, signed first root and public defaults.

## Virtual tests on 2026-12-27

The packaged 6.18.71 Image booted on a virtual Cortex-A53. The Wi-Fi,
WireGuard and zram modules loaded, swap worked, and the backlight and
charger board probes rejected the virtual board as expected.

The pull tests used separate disposable A/B installations with the 6.15
virtio kernel, QEMU's `max` CPU and the same two signed test releases. The
browser selected each action. Download left release 1 running until a separate
reboot. Download + upgrade requested the reboot itself. In both cases
release 2 started in slot B, passed health assessment and allowed rollback
to slot A. The VM test sets its clock from the host for TLS because its
network has no public time source. These tests do not verify hardware
charging or a combined 6.18 and A/B installation on the Samsung.

## Hardware test on one SM-A260F, 2026-12-27

After backing up the original files and EFI partition, the laptop seeded a
private copy of the shared state with the existing device identity and data.
The signed root and EFI partition were unchanged. This was a supervised
fresh installation using the existing U-Boot. The public kit has no such
private state. All 18 RAM transfers and 16 USERDATA writes were acknowledged.

| Test | Observed result |
| --- | --- |
| Initial boot | A, release 2. The original SSH identity and Wi-Fi profile worked. |
| Altered manifest | Verification failed before staging. |
| Signed update | B, release 3. The timer accepted it after the hardware and service checks passed. |
| Manual rollback | A, release 2. The updater refused to replay release 3. |
| Two unconfirmed boots | B, release 4. Orderly reboots at 38 and 33 seconds left one attempt, then zero. The next boot selected A, release 2 automatically. |
| Shared state | File hashes, hostname, SSH authorization, console login, TLS key, Wi-Fi configuration and timezone survived. Dashboard, charger, firewall and HTTPS checks passed. |

Releases 3 and 4 exercised the same software with distinct signed version
numbers and root UUIDs. Release 5 adds the [web console](generic/README.md#web-console)
and retains the shared login format used by release 2. Release 6 adds rootless Podman and
requires ext4 file capabilities. Release 7 adds web management of two offline apps
and starts the app user manager at boot when an existing store is present.
Check enabled user services before updating. App data and web settings in
the store persist independently of slot selection. After staging 7, use
8 or higher even if you roll back to release 6. DHCP changed the IP
address between boots. Prefer the dashboard's .local name and verify the
current certificate fingerprint when it changes. These tests used orderly
reboots. Power loss during a write, a hard hang, an incompatible data
migration and recovery from a damaged ESP remain untested.
