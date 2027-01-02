<img src="assets/icon.svg" width="56" height="56" alt="">

# Mobile Linux

Run a Linux server on a **Samsung Galaxy A2 Core SM-A260F**. It boots
ARM64 Linux from internal storage, shows network and battery status on the
phone, and gives you an HTTPS console with a shared terminal over Wi-Fi.

**[Illustrated guide](docs/index.html)** · [Install](INSTALL.md) · [First boot](generic/README.md#set-up-a-phone) · [Build](BUILD.md) · [Release notes](CHANGELOG.md)

<p>
  <a href="docs/images/dashboard.png"><img src="docs/images/dashboard.png" width="31%" alt="Phone dashboard showing Wi-Fi, server and battery status"></a>
  <a href="docs/images/console.png"><img src="docs/images/console.png" width="65%" alt="Web console showing the server overview and resource use"></a>
</p>

Both views use sample data. Open [docs/index.html](docs/index.html) in a
browser for the offline guide. Both screenshots are embedded in the HTML.
Links to the longer Markdown guides work from a full checkout.

## Before installing

This experimental port targets the **8 GB SM-A260F** (`a2corelte`) with the
verified 5,544 MiB USERDATA layout. Hardware testing covers one handset.
**Both fresh installers erase USERDATA.** Back up your files and obtain
matching stock firmware before changing the bootloader.

| Choose | Best for | Updates |
| --- | --- | --- |
| [Single root](INSTALL.md) | More space in one filesystem | Fresh installer replaces the installation |
| [Experimental A/B](MAINTENANCE.md#ab-releases-and-rollback) | Testing signed releases with a fallback | Stage to the inactive root and reboot when ready |

Use the [installation guide](INSTALL.md) with the selected installer kit.
The source checkout excludes images, keys and stock firmware. In an extracted
kit, run `./scripts/install-phone --check` for offline checks and
`./scripts/install-phone --probe` for a read-only Android check.
If a flash stalls, [check the recorded status](INSTALL.md#reinstall-or-recover)
before attempting another write.

## Bring the server online

1. **Set up Wi-Fi.** Join the hotspot shown on the phone. Open
   `https://10.42.0.1/`, compare the certificate fingerprint with the display,
   and choose a 2.4 GHz WPA2 Personal network and time zone.
2. **Claim the console.** Rejoin that network and open the HTTPS address
   on the display. Verify its fingerprint. Follow the [first-login instructions](generic/README.md#set-up-a-phone)
   to enter the phone code and choose your own web credentials.
3. **Open the terminal.** Bookmark the phone's `.local` name. Use its current
   IP address if local discovery fails. The [web console](generic/README.md#web-console)
   shares terminal sessions and grants administrator access. SSH accepts
   keys for `operator` once you add a public key.

Keep the phone on a trusted LAN. The screen dims after 30 seconds.
Tap to wake it, press Power briefly to blank it, or hold Power for three
seconds to request an orderly shutdown. See [display controls](BUILD.md#phone-status-screen).

## Operate and maintain

[GitHub Releases](https://github.com/donovanm21/a2core/releases) is the
source for new signed releases. The [release guide](RELEASES.md) covers
verifying downloads and using the optional private feed.

- **Power.** On the verified charger, release 10 pauses at 98% and can resume
  below 80%. The battery supplies the phone during the pause, even on USB.
  See [charging and alerts](generic/README.md#charge-limit) and the
  [fuel gauge investigation](kernel/gauge/README.md).
- **Updates.** Starting with A/B release 11, open **Maintenance → System updates**
  to [check GitHub directly](MAINTENANCE.md#github-releases). Stage the signed
  release for the next boot or upgrade immediately. Back up shared data first.
  Release 10 needs the [private feed](MAINTENANCE.md#private-https-feed)
  or a manual signed update to reach release 11.
- **Apps.** The [optional Podman profile](containers/README.md) adds
  rootless containers, logs, metrics and start-on-boot controls.
- **Troubleshooting.** See [common problems](SUPPORT.md), [maintenance checks](MAINTENANCE.md)
  and [security reporting](SECURITY.md).

## Development

Choose a [build profile](BUILD.md#build-profiles) or supply a TOML file to
select Podman, container management, web updates and automatic gauge switching.
Preview with `./scripts/build-generic --profile full --print-features`.

[Build and hardware notes](BUILD.md) · [Contributing](CONTRIBUTING.md) · [Agent instructions](AGENTS.md) · [Release tags](RELEASES.md) · [Code of conduct](CODE_OF_CONDUCT.md)

Created in [T3 Code](https://t3.codes).
