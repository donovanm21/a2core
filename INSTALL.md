# Install Mobile Linux on a Galaxy A2 Core

This installer targets **SM-A260F / a2corelte**, the 8 GB model with the
verified 5,544 MiB USERDATA layout. Use one phone at a time. The manual
procedure and the automated USERDATA-only Fastboot path were tested on
one handset. The complete automated Android-to-U-Boot workflow has been
tested with simulated USB tools and recorded responses.

**An install erases the phone's user data.** Back up files and save matching
Samsung stock firmware for this exact phone and bootloader revision first.
Keep access to the original Google account. A PIT backup describes the
partition layout and cannot restore your files. The kit contains no stock
firmware. Bootloader changes may void warranty or disable Samsung features.

## Prepare the laptop

Use Linux with Python 3.9+, ADB, Fastboot and Heimdall. The versions used
for the original install were platform-tools 34.0.5 and Heimdall 2.1.0.
Allow about 300 MiB of temporary space in addition to the extracted kit.
On Ubuntu the package names are typically `adb`, `fastboot` and
`heimdall-flash`. Run as your desktop user. Set `ADB`, `FASTBOOT` or
`HEIMDALL` to override the executable. The installer also recognizes
the original laptop's extracted tools under `~/.cache/mobile-linux/`.

If you received an archive, verify the checksum against a trusted copy.
Run these commands in the directory containing both downloaded files.

```sh
sha256sum -c a2core-installer.tar.gz.sha256
tar -xzf a2core-installer.tar.gz
cd a2core-installer
./scripts/install-phone --check
```

In the project checkout, just run `./scripts/install-phone --check`.
The default invocation does the same offline check. It verifies both
checksums, the BOOT container, sparse chunk lengths, expanded size and
tool availability. Checksums detect corruption and do not authenticate
an unknown source.

If the laptop lacks Download Mode or Fastboot USB permissions, the
optional rules below grant access to the active local desktop session.
Review [the rules](scripts/70-a2core-usb.rules) first. They cover the USB
product IDs used in this project. Install once and reconnect the phone.

```sh
sudo install -m 0644 scripts/70-a2core-usb.rules /etc/udev/rules.d/70-a2core-usb.rules
sudo udevadm control --reload-rules
```

## Install on a new phone

1. Check **Settings → About phone → SM-A260F**. Complete the phone's
   supported OEM unlock procedure and enable USB debugging. The installer
   never unlocks the bootloader. A locked phone or a Download Mode warning
   blocking custom binaries is a stop condition.
2. Charge to at least 50%. Connect a known-good data cable directly to
   the laptop. Disconnect other Android and Download Mode devices. Keep
   this phone on the same port throughout. Unlock Android and authorize ADB.
3. Run `./scripts/install-phone --probe` for a read-only Android check.
   Confirm the reported bootloader matches your recovery set. The script checks
   the model, device, unlock state, battery, partition names and measured sizes.
4. Run `./scripts/install-phone --install`. Type `ERASE SM-A260F` only
   after verifying the target and backups. The installer reboots to Download
   Mode, saves the PIT and checks the header and all 31 entries against the
   known layout. No PIT is written.
5. Check the Download Mode screen. At the prompt, hold Volume Down and
   press Enter on the laptop to write U-Boot to **BOOT**. Release Volume
   Down when the U-Boot menu appears. Highlight **Enter Fastboot Mode**
   with the volume keys and select with Power. The installer waits up to
   three minutes for this step.
6. Leave the cable connected. The installer verifies U-Boot, the board,
   partition sizes and download limit. It tests the USB link using RAM-only
   transfers, repeats the checks and flashes **USERDATA** in 16 MiB chunks.
   The final write alone previously took over two minutes. The installer
   only requests a reboot after all writes have been acknowledged.
7. Watch the phone for the setup hotspot. Follow [the setup guide](generic/README.md)
   to choose Wi-Fi and time zone, claim the terminal with the code on the
   phone, and set a password. Check that the dashboard appears and the
   HTTPS terminal works before marking the device ready.

The installer never writes directly to the whole eMMC, SYSTEM, RECOVERY
or EFS. A successful tool response confirms transfer, not a verified boot.

## Reinstall or recover

For an SM-A260F already running this project's U-Boot, select **Enter
Fastboot Mode** and run `./scripts/install-phone --fastboot`. This skips
Android, the PIT read and BOOT. It **erases USERDATA**, including existing
Linux configuration. Check the phone label yourself, charge it and save
your files first. Fastboot can verify the board and geometry but cannot
perform the original Android model, battery or unlock checks.

Each installation keeps a private record under
`~/.local/state/mobile-linux/`. The status file tracks image digests
and write acknowledgements. Full installs also keep the device PIT.
No serial or IMEI is required. Keep this directory private.

- If the probe or PIT comparison fails, stop and investigate the mismatch.
  Do not force a flash or repartition.
- If BOOT was acknowledged but the menu was missed, get back to the
  U-Boot menu with Volume Down during startup, then use the Fastboot path.
- If a write stalls, keep USB and power connected. If a write started
  without an acknowledgement, leave the device in its current mode and
  check its screen and the saved status before taking further action.
  A lost reply can mean the device is still writing. The script never
  retries a flash automatically.
- If USERDATA was acknowledged and only the reboot failed, try the
  bootloader's normal reboot action after confirming writes are complete.
  No reinstall is needed just to reboot.
