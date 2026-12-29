# Rootless containers on the SM-A260F

Release 7 adds an enrolled **Containers** tab to the rootless Podman and
Quadlet profile introduced in release 6. No registry credentials or running
workloads ship with this image. The standard build remains available
without this optional profile. Use trusted ARM64 workloads only. Releases 9 and 10 use Linux 6.18 LTS.
The original release 7 build used Linux 6.15.

## Web console

Open the enrolled HTTPS dashboard and choose **Containers**. The first visit
prepares the app store. Allow a minute on a fresh device.

1. Choose **Create container** for **Heartbeat** (UTC timestamps) or **Load
   monitor** (one, five and fifteen minute system load). This imports a
   shared ARM64 BusyBox image from local system files if needed.
2. Choose **Start** and open **Logs**. The apps write every 15 seconds.
   CPU and memory are sampled for the service while this view is visible.
   CPU shows a percentage of one core starting with the second reading.
   Logs show up to 50 recent lines from the last 8 KiB, with a 256 KiB
   log limit for each container.
3. Select **Start on boot** to start the app when the app user manager
   starts. **Stop** affects this run. Untick the option to disable future
   starts. **Restart** replaces the current process.
4. Stop an app before **Remove**. Removal deletes its definition and logs.
   **Delete image** is available once both definitions are removed. You can
   install the shared image again without internet access.

The two catalogue apps run with no external network, no capabilities, a
read-only root, no new privileges, 128 MiB memory, no swap and 64 tasks each.
The console manages only these two reserved names (a2web-heartbeat and
a2web-load) and the localhost/a2core-tools:1 image. Leave these names and the
catalogue files under the app home to the manager. Use the terminal for
custom workloads. There are no registry pulls or user-supplied commands,
ports, paths or mounts in this interface.

The enrolled HTTPS server forwards same-origin JSON requests with a custom
header to a private Unix socket. The controller runs as a2apps. The Podman API
stays masked. For diagnostics use the enrolled terminal.

```sh
doas journalctl -b -u a2core-manager -u a2core-apps-boot
doas journalctl -b _UID=1101 -n 50
```

## Operator commands

From SSH or the enrolled web terminal, use the dedicated account through
the wrapper. The first command prepares storage and starts the user manager.

```sh
doas a2core-app info
doas a2core-app ps -a
doas a2core-app images
doas a2core-app system df
doas a2core-app unit list-units --type=service
df -h /srv /var/lib/a2apps
```

The wrapper runs Podman as `a2apps` (1101) with a clean environment and
the app user's bus. Its `unit` subcommand calls the user's systemctl.
Running `doas podman` directly would run a different engine as root.
The app account has no SSH authorization, interactive login or doas rule.
Its subordinate UID and GID range is 100000–165535. Keep this allocation
stable on future releases. Both system and user Podman API units are masked.
The catalogue uses the existing HTTPS listener.

### Storage

The store is a 512 MiB ext4 filesystem backed by
`/srv/.a2core-apps/store.ext4`, mounted with nodev and nosuid at
`/var/lib/a2apps`. The first allocation requires 512 MiB plus 768 MiB free
for update staging. The reserve is checked at creation. Other writes to
shared storage can still consume space. Images, layers and named volumes
share the store. External bind mounts and host logs have separate limits.
Avoid bind mounts of host credentials, runtime sockets and the operator home.

The backing file persists under /srv on A/B systems. Release 5 ignores it.
Release 6 has no catalogue target. On release 7, the presence of this
store starts the app user manager at boot. Only definitions with an
appropriate install target start automatically. Review existing user
services before upgrading. The web option targets a2core-catalog.target.
An OS rollback does not roll back app data. Back up important data separately
and check storage compatibility before changing runtime versions.
The helper refuses an existing invalid path. It never formats an existing
store. Inspect failed startup with the following commands.

```sh
doas journalctl -b -u a2core-apps-prepare -u var-lib-a2apps.mount -u user@1101.service
doas a2core-update status
```

### Managed workloads

For repeatable services, use a reviewed [user Quadlet](https://docs.podman.io/en/latest/markdown/podman-systemd.unit.5.html)
under `/etc/containers/systemd/users/1101/`. Include it in each signed root that
should run the service. A file created manually under /etc is local to the
current slot. Load a trusted ARM64 image and use its full ID with
`Pull=never`. The [test fixture](../tests/containers-guest) shows the offline
settings. Its 128 MiB and 64-task limits apply to that unit. The CLI permits
other options and has no universal per-workload quota. CPU weight is relative.
The kernel lacks hard CPU bandwidth control.

Use `doas a2core-app unit daemon-reload` after changing definitions. Start
and stop a specific unit with `doas a2core-app unit start NAME.service`
and `doas a2core-app unit stop NAME.service`. For automatic startup of a custom service add an Install section with
`WantedBy=default.target` after testing. Remove it and reload to disable
startup. The CLI autostart command controls login lingering only. Disabling
lingering does not disable the release 7 boot unit. Stop running apps separately.

## Build and test

After setting up the project's build tools, rebuild the kernel and VM image
so both support ext4 file capabilities. Then build and check the optional
profile before signing a new A/B release.

```sh
scripts/build-kernel
scripts/prepare-rootfs
scripts/build-generic --containers
python3 tests/check_generic_artifact.py
scripts/security-audit
scripts/test-ab --containers
```

The A/B test boots a disposable VM twice to check app autostart and cleanup.
Set `A2CORE_TEST_BROWSER` to a Chromium executable with Python Playwright and
websocket-client installed to also exercise the enrolled HTTPS interface. The standalone single-root check is
`scripts/test-generic --containers`. For patch reviews use
`scripts/build-patch --containers`. A plain `scripts/build-generic` omits
the runtime. Check the resulting package inventory before signing.
