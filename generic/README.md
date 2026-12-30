# A2 Core reusable image

This build targets the SM-A260F with this project's U-Boot already in BOOT.
The sparse image is for the 5,813,305,344-byte **USERDATA partition only**.
Flashing replaces existing Linux or Android user data. The build and tests
never flash the phone. Keep the original private image for rollback.

## Set up a phone

1. **Join the hotspot.** On another device, join the WPA2 network named
   `A2-Core-XXXX` using the random password displayed on the phone. Choose
   to stay on this network if the device reports no internet access. Open
   `https://10.42.0.1/` and compare the site's SHA-256 certificate fingerprint
   with both lines on the phone before accepting a local certificate exception.
   Enter the exact name and password of a 2.4 GHz WPA2 Personal network.
   Select a city that uses your time zone. UTC is the initial default.
   This page has no shell. The radio switches away from the hotspot while
   trying the network. If it fails, follow the phone's screen to rejoin
   the hotspot and try again.
2. **Claim the web terminal.** Join the chosen Wi-Fi network on your other
   device and open the new HTTPS address on the phone. Check the certificate
   fingerprint again. Sign in with `operator` and `a2core-setup`. These
   credentials can only launch the enrollment prompt. Enter the 12-character
   code from the phone, then choose a web username and a password of 12 to
   72 printable ASCII characters. Confirm it. Open a new private browser
   window and use the new login if your browser cached the starter credentials.
3. **Use the server.** The code disappears and the phone shows its status
   dashboard. Open the HTTPS root with your new login, then select **Open
   terminal**. Signed-in clients see each other's input and output in a
   shared tmux session. The banner
   explains how to change credentials. Run `console-login` to replace the
   web username and password. Save your work first. The change restarts the
   web terminal and ends its jobs. Closing the browser alone leaves jobs
   running. Anyone with these credentials can administer the phone via
   `doas`. Keep them private.

### Optional rootless containers

On builds with `a2core-app`, see the included container guide under
`containers/README.md`. Run `doas a2core-app info` for initial setup and
`doas a2core-app ps -a` to inspect the dedicated app account. Initial setup
allocates 512 MiB. No container is started by default.

### Web console

Use the HTTPS address shown on the phone. With local name resolution, the
address looks like `https://a2core-0123abcd.local/`. A bookmark to
`/terminal/` opens the terminal directly after enrollment. **Overview**
in the terminal returns to the dashboard without ending the session.

- **Overview** shows Wi-Fi, IP address, uptime, CPU, memory, storage,
  battery and device time. Charts build up over about ten minutes. When
  the browser reports stale data, check the phone's connection and address.
- **Services** searches a fixed list and shows service state, restarts and
  the last 24 observed changes since the collector started. Short transitions
  between samples may be missed. Use the terminal for full logs.
- **Maintenance** shows the last LAN checks, certificate fingerprint and
  expiry, charge thresholds and A/B slot states. After boot, allow time for
  the first assessment. Single-root installs show A/B as unavailable.
  Use `doas a2core-security` and, on A/B, `doas a2core-update status` to
  refresh the underlying reports. Review kernel and package updates separately.

These three panels read a local snapshot about every ten seconds while visible.
The optional **Containers** tab introduced in release 7 has write controls for two
offline apps. Choose **Create container**, then **Start** and **Logs**.
See the [app guide](../containers/README.md) for limits and automatic startup.
All panels use the same administrator login as the
terminal. Close all private windows after use on a shared computer. The
browser can cache the login even after closing a tab.

The Linux user stays `operator`. The image ships with no authorized SSH keys
and SSH password login is disabled. Install your own public key in
`~/.ssh/authorized_keys` with mode 600 from the enrolled terminal if desired.
The dashboard's SSH indicator reflects a local listener, not key availability.

## Finding a phone

On first boot the image replaces the placeholder `a2core` in `/etc/hostname`
with a random name such as `a2core-0123abcd`. The name stays the same across
reboots and Wi-Fi changes. Flashing a fresh image generates a new name.
Use the clean installer for each phone. Cloning an initialized disk also
copies its name, credentials and private keys.

Once connected, open `https://a2core-0123abcd.local/` using the actual name
on the dashboard. With a key installed, use `ssh operator@a2core-0123abcd.local`.
The phone announces its name using multicast DNS on the configured Wi-Fi.
The discovery fix following release 7 refreshes the phone's IPv4 record
every minute. This helps on networks where clients receive announcements
but the phone misses incoming discovery queries.
If the name stops resolving, open the current IP on the phone's screen.
On networks with local DNS, the short hostname (for example,
`https://a2core-0123abcd/`) may also work. Both are on the phone's certificate.
The setup hotspot keeps mDNS off and uses `https://10.42.0.1/`.
Check the certificate fingerprint when it changes, even at the same name.

## Charge limit

The reusable image loads `a2core-charger.service` at boot on the SM-A260F.
On the verified S2MU005 revision 4 it samples the battery every five seconds.
With USB connected it pauses charging at **98% or above**. If the phone
starts above 98%, the battery will discharge gradually. The dashboard shows
**Paused** during a hold with USB power present. This board draws from the
battery during the pause, so expect a cycle rather than a fixed reading.

**Below 80%** (79% or less on this gauge), the driver can restore the
charging mode it previously paused. It requires valid USB and battery
status, the observed idle mode,
a gauge temperature from 5°C to below 40°C, and voltage from 3.0 to 4.2 V.
At exactly 80% a previous hold stays in effect. After resuming, charging
continues through 80% until the next 98% reading, subject to the hardware
protections. The driver does not force a top-up if the PMIC stops earlier.
Unexpected readings can leave the phone discharging even on USB. It will
never start a charger found disabled at probe. The charge limit only operates
while this Linux driver is running. Boot firmware and powered-off charging
can behave differently. Avoid unloading the modules during a hold.

To check the driver from the terminal, run the following.

```sh
systemctl status a2core-charger
cat /sys/class/power_supply/a2core-charger/uevent
doas journalctl -k -b | grep a2core-charger
```

Check for `CHARGE_CONTROL_START_THRESHOLD=80` and
`CHARGE_CONTROL_END_THRESHOLD=98`. During a pause, look for `ONLINE=1`
and `CHARGE_BEHAVIOUR=inhibit-charge`.
The thresholds are read-only. A failed service or missing device means
the cap is unavailable. Check the logs if the charge level keeps dropping
below 80% with power connected. Only the tested PMIC revision is supported.

On release 11, a prolonged experimental hold produced repeated
`resume blocked` messages with `status 80 d0 77 4a`. USB was present but
the internal VMID readings differed from the verified idle state. The
driver kept charging inhibited. With normal temperature and no battery
warning, disconnecting USB for about 15 seconds and reconnecting the same
source restored automatic charging on the test phone without a reboot.
Verify `STATUS=Charging`, negative `current_now` under
`/sys/class/power_supply/s2mu005-fg/` and a rising percentage. If charging
stays blocked, preserve the logs and investigate before another trial.
Keep the charger checks enabled.

### Automatic gauge fallback

On A/B release 12, `a2core-gauge.service` watches for a fresh charge
followed by a 98% pause. At 96% it can switch a verified gauge to current
mode. It returns to voltage mode at or below 4.08 V. A percentage correction
may follow. This does not change the 80/98 charger limits. The one-hour
timeout and fault guards also restore voltage mode. An unexpected exit
disables further switches for that boot. See the
[gauge checks](../kernel/gauge/README.md) in the source tree.

## Battery monitor

`a2core-battery.service` reads the S2MU005 fuel gauge every five seconds,
even while the display is off. The dashboard shows warnings and a countdown
before Linux requests an orderly shutdown.

| Battery reading | Default action |
| --- | --- |
| 15% or lower without net charging | Show a low battery warning. |
| 5% or lower without net charging for 60 seconds | Power off. Charging or recovering above 5% cancels this timer. |
| 40°C or higher | Warn to disconnect power and let the phone cool. |
| 45°C or higher for 30 seconds | Power off even if charging. Cooling below 45°C cancels this timer. |

The earliest active shutdown timer wins. On this kernel a current below
−20 mA counts as net charging. Recheck the sign after any driver change.
Missing or invalid readings interrupt the timer that depends on them.
Check the gauge if the dashboard reports a missing reading.

These are project defaults, separate from the hardware charge limiter.
Powering off Linux cannot guarantee that charging stops.
See [Samsung's battery care guidance](https://www.samsung.com/us/support/galaxy-battery/care-and-maintenance/).

Inspect events with `doas journalctl -u a2core-battery -b`. To override the
defaults, create `/etc/default/a2core-battery` as root with one setting per
line, then run `doas systemctl restart a2core-battery`. Use whole percentages
and degrees Celsius. Invalid settings restore all four defaults.

```ini
LOW=15
CRITICAL=5
WARM=40
HOT=45
```

## Date and time

The setup form uses the phone's installed IANA time zone list. A successful
connection saves your choice for Linux, the dashboard and new terminals.
If setup runs again it preselects the saved zone. Unsuccessful Wi-Fi attempts
leave the old choice intact. Local daylight-saving transitions follow tzdata.
There is no IP geolocation or browser location request.

The phone synchronizes the UTC clock with internet time servers using
systemd-timesyncd when NTP is reachable. It can join a local network without
internet access, but the clock may be inaccurate until it synchronizes.
Use `timedatectl status` to check the zone and synchronization state. For a
later manual change, choose a name from `timedatectl list-timezones` and run
`doas timedatectl set-timezone Europe/Paris` with your choice, then
`doas systemctl try-restart a2core-screen`. Existing terminal processes
may need a fresh window to pick up a change.

## Wi-Fi recovery

The controller checks Wi-Fi association and an IPv4 address every five
seconds. It gives a saved network three minutes to reconnect before starting
the hotspot. An upstream internet outage alone does not trigger setup. Once
the hotspot starts, reconnect through its setup page. The setup password is
generated afresh on entering recovery. A failed attempt retains the previous
saved profile. When a new connection succeeds, the device replaces the saved
profile, retains any existing web login and returns to the dashboard.
No Wi-Fi password is entered in a terminal command or shown in the logs.
Keep physical access to the screen private while setup codes are displayed.

Local HTTPS certificates are generated on the phone. A LAN address change
can cause a new certificate. Verify its SHA-256 fingerprint before entering
credentials. For an enrolled phone, a previously trusted SSH session can
read `/etc/a2core-console/fingerprint`. The hotspot has its own certificate.

## Build and test

Prepare the existing kernel, QEMU test kernel, package cache and boot
artifacts as described in the repository’s `BUILD.md`. The laptop's extracted
cross compiler, Python with Pillow, Ubuntu Sans and the sparse image
utilities are needed. From the repository root run the following.

```sh
source "$HOME/.cache/mobile-linux/a2-boot/env"
./scripts/build-generic
(cd artifacts/generic && sha256sum -c a2core-userdata.simg.sha256)
python3 tests/check_generic_artifact.py
python3 tests/test_battery.py
python3 tests/test_timezone.py
./scripts/test-generic
./scripts/test-generic --internal
source "$HOME/.cache/mobile-linux/a2-build/tools/env"
./scripts/test-generic --radio
```

The login tests require the Python websocket-client package. VM tests use
temporary copies of the ARM64 filesystem, a throwaway SSH key and QEMU
loopback forwarding. The default test uses a simulated hot battery to check
that the watchdog powers off the VM. The internal test expands the packed image, inserts the
VM kernel and virtual device tree on a disposable eMMC copy, boots U-Boot
and checks the nested USERDATA root before exercising enrollment.
The radio test builds a test-only mac80211_hwsim module
from the cached Linux source. It uses two simulated radios with an isolated
client namespace. The test shortens the recovery delay to ten seconds and
keeps a management connection over separate virtual Ethernet. The test
module and credentials are never packaged in the image.

The public build outputs are `artifacts/generic/a2core-userdata.simg` and its
SHA-256 checksum. A regular build needs no preconfigured Wi-Fi. For an
optional private copy that skips hotspot setup, run
`./scripts/provision-generic "saved Wi-Fi profile" --key /path/to/key.pub`.
This shortcut uses UTC until you choose another zone. The SSH key is optional. The resulting private copy contains network
credentials and belongs outside the shared image directory.

Use `doas journalctl -u a2core-wifi -u a2core-console -u a2core-terminal -b`
to diagnose startup. The legacy private installer targets the separate
private account and should not be used to update this build.

## Security maintenance

Use `doas a2core-security` for a local report. The firewall allows SSH and
HTTPS from the saved Wi-Fi subnet and only setup HTTPS and DHCP on the
hotspot. SSH accepts operator keys only. Keep the device off the public
internet. Check the phone's fingerprint again when its HTTPS certificate
renews or the IP changes. The security timer checks twice daily. Package
and kernel patches are reviewed separately on the build machine. Releases 9
and 10 use Linux 6.18 LTS. Older 6.15 builds are outside upstream maintenance.

Only the separate experimental A/B installer includes `a2core-update`.
Use `doas a2core-update status` on those phones. Read the maintenance
guide before staging a release or switching layouts. Flashing either
installer replaces the entire contents of USERDATA.
