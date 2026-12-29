# Working on Mobile Linux

This tree builds a native ARM64 server for the **8 GB Samsung SM-A260F**
(`a2corelte`). Start with [README](README.md) and [build notes](BUILD.md).
Use [INSTALL](INSTALL.md) for physical installs and [MAINTENANCE](MAINTENANCE.md)
for signed updates and rollback.

## Where to work

| Change | Source | Fast check |
| --- | --- | --- |
| Screen and keys | `screen/`, `kernel/backlight/` | `tests/test_controls.c` |
| Charging, alerts | `kernel/charger/`, `generic/battery.py` | `tests/test_charger.c`, `tests/test_battery.py` |
| Wi-Fi, enrollment, LAN access | `generic/` | `tests/test_discovery.py`, `tests/test_security.py` |
| Web console | `console/dashboard.html`, `generic/status.py`, `generic/stage` | `tests/test_status.py`, then VM browser checks |
| Apps | `containers/` | `tests/test_catalog.py`, `tests/test_container_store.py` |
| Boot and updates | `kernel/`, `rootfs/`, `updates/`, `scripts/` | `tests/test_install_phone.py`, `tests/test_updates.py`, `tests/test_pull.py` |

## Working conventions

- Run commands from the repository root. Check the working tree first.
  Keep user changes intact and edit source files outside generated directories.
- Follow the [contributor checks](CONTRIBUTING.md#local-checks). Use disposable
  QEMU copies for boot, Wi-Fi, enrollment and slot tests. Report which checks
  used synthetic data, a VM or physical hardware.
- Trace reusable builds through `scripts/build-generic` and `generic/stage`.
  Some console files also serve the private build. Check both paths when
  changing shared templates. Keep the generic image free of setup secrets.
- The phone kernel and QEMU kernel can share a version string. Verify the
  board configuration and build ID before testing a module. On the pinned
  gauge driver positive current means discharge. Check the sign on new drivers.
- Use synthetic names, IP addresses and readings in `docs/`. Keep the guide
  usable offline, include alt text and check the README links and images.

## Hardware and releases

- Use a phone only within the scope of the operator's request. Keep diagnostics
  read-only unless the task includes changes. Preserve an active test's
  conditions and check for an earlier operation before repeating it.
- A fresh install erases USERDATA. Keep installer confirmations, device and
  layout checks, and the RAM transfer test intact. Never retry an ambiguous
  write automatically. Check the phone and saved installation state first.
- Preserve signature, target, version, power and readback checks. A/B updates
  replace the inactive slot. Both releases share state, so test compatibility
  in both directions. Keep signing keys, firmware, logs and images outside Git.
- Use [the release procedure](RELEASES.md). The public repository starts
  with a clean snapshot. Keep the earlier development history and tags private.
  Only publish the requested branch or a reviewed new release tag.
