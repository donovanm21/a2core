# Web console and container review

SM-A260F, 2026-12-27. The [enrolled console](generic/README.md#web-console)
uses the existing HTTPS listener. See the [release 7 operator guide](containers/README.md) for the optional container profile.

This review records the release 7 trial. Releases 9 and 10 use
[Linux 6.18 LTS](MAINTENANCE.md#linux-618-lts).

## Recommendation

Use a dedicated rootless Podman service for a small, trusted application.
Keep containers optional and manage them through systemd first. Leave the
engine API disabled. The release 7 kernel was already end-of-life during the trial.
Keep workloads limited to trusted code.

## Web console

The current UI embeds the ttyd client from the verified package and inserts
[the mobile toolbar](console/toolbar.html) in [the page builder](console/page.py).
nginx terminates HTTPS, checks host and WebSocket origin, rate limits requests,
and proxies to ttyd over a Unix socket. [The generic build](generic/stage)
rewrites the private templates for the operator account and dynamic hostname.
The setup terminal only runs the enrollment flow. After enrollment all
clients share a writable tmux session and the operator can become root without
a second password. HTTP Basic authentication is cached by browsers. There
is no independent read-only viewer or reliable per-browser logout.

| View | Implementation | Important boundary |
| --- | --- | --- |
| Overview | Hostname, SSID, IP, uptime, timezone and sync, memory, storage, battery temperature, current and charge limit | Show disconnected, unknown and stale states explicitly. Never return hotspot keys or setup codes. |
| Maintenance | Last successful checks, certificate expiry, OS release, active slot and remaining attempts | Detect single-root installs. Never mount the ESP in an HTTP handler. |
| Terminal | Preserve existing client and session across navigation | Keep initial enrollment separate. Warn that signed-in clients share keystrokes and output. |
| Services | Fixed list with sampled state changes | Avoid a general journal reader, file browser or arbitrary command endpoint. |
| Containers | Offline catalogue, lifecycle, metrics, boot policy, log tail and local image controls | Only two approved apps. The manager runs as a2apps over a private Unix socket. |

The [generic routes](generic/console-routes.conf) require the enrolled login
for the dashboard, `/api/status` and `/terminal/`. The hotspot only offers Wi-Fi
and timezone setup. The starter login opens the enrollment terminal at `/`.
The [collector](generic/status.py) uses a dynamic systemd user, writes
an atomic snapshot under /run, and keeps bounded history in RAM. It reads
the LAN checks and the updater's validated boot entries from local snapshots.
The status endpoint serves a static file and never mounts the ESP. Status strings are
rendered as text. The browser uses local assets and pauses polling when hidden.

Set `A2CORE_TEST_BROWSER` to a Chromium executable when running
`scripts/test-generic --internal` with Playwright installed to include
mobile and desktop browser checks in the disposable guest test.

### Release 7 container controls

The optional [route](containers/routes.conf) is gated on enrollment and
requires authenticated same-origin POST, JSON and a custom request header.
nginx strips the credentials before forwarding to the [manager](containers/manager.py).
The manager accepts a fixed action and, where applicable, one of two app
identifiers. It invokes Podman and systemctl as the app user. Quadlets pin
the imported image by ID and use a dedicated user target for autostart.
The web console cannot specify commands, mounts, images or network options.
The full administrator terminal remains accessible with the same login.

## Future work

1. Before adding buttons for upgrades, restarts or power, add expiring
   server-side sessions, explicit logout, session revocation on password
   rotation and separation between viewer and owner. Require fresh owner
   confirmation for disruptive changes. Use exact-origin checks, secure
   cookies, CSRF tokens, POST only and fixed actions with a narrowly scoped
   helper. Rate-limit operations and record outcomes without secrets.
   Follow [OWASP WebSocket guidance](https://cheatsheetseries.owasp.org/cheatsheets/WebSocket_Security_Cheat_Sheet.html)
   and [CSRF prevention guidance](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html).
2. Extend tests to loss of Wi-Fi, two
   browser sessions, revoked sessions, missing sensors, low disk and recovery
   from an interrupted update. Do not expose update controls until physical
   A/B boot counting and local recovery are tested.

## Container readiness

### Hardware and VM results

The SM-A260F running release 5 in B had 745 MiB available out of 962 MiB of
RAM at one reading, 481 MiB compressed swap, 692 MiB free on the running
root and 3.0 GiB free on shared state. Release 2 occupied A at that point.
The initial container tests below ran in disposable ARM64 guests.

| Check | Result |
| --- | --- |
| Kernel | The baseline VM lost the file capabilities on Alpine's newuidmap and newgidmap helpers. Podman failed at newuidmap. Enabling only CONFIG_EXT4_FS_SECURITY in the VM kernel preserved both capabilities and allowed rootless UID mapping. |
| Packages | 34 additional verified APKs, including Podman 6.2.1, podman-systemd, crun 1.31 and shadow-subids. Used root space grew from 247.4 to 318.1 MiB in the VM. |
| Service | The package supplied the user Quadlet generator. The isolated service started offline, including after restarting its user manager. The signal-aware test process stopped cleanly. |
| Storage | Native overlay on a separate 512 MiB ext4 test disk mounted nodev,nosuid. The initial tiny BusyBox fixture used about 2 MiB in the service home. Release 6 shares one 512 MiB store across apps. |
| Limits | The workload's cgroup showed 128 MiB memory, zero swap and 64 tasks. CPUWeight was 25 on its parent service. CONFIG_CFS_BANDWIDTH is disabled, so there is no hard CPU quota. One startup peaked at about 33 MiB for the unit. Size each real app separately. |
| Isolation | UID 65534 inside mapped to 165533 in the guest. No capabilities, no new privileges, seccomp filter active, only loopback, read-only overlay root. SSH, HTTPS and the firewall remained active after stop. |

### Release 6 on the Samsung

The phone booted and accepted signed release 6 in A after one reboot.
Release 5 in B remains available for rollback. SSH, the authenticated
HTTPS console, Wi-Fi, charge protection and all 13 monitored services
passed the post-update checks.

Rootless Podman 6.2.1 and crun ran a local ARM64 BusyBox image through
a temporary Quadlet. UID 65534 mapped to 165533 on the phone. The test
confirmed read-only overlay, loopback-only networking, seccomp, no new
privileges and no capabilities. Its cgroup enforced 128 MiB of memory,
zero swap and 64 tasks. The process stopped cleanly. After removing the
test unit, image and update upload, the 512 MiB store had about 471 MiB
free and shared state had 2.5 GiB free.

No app was left running or enabled at boot. Networked workloads, app
restart across a phone reboot and rollback with populated app data
remain untested on hardware.

### Release 7 on the Samsung

The signed update replaced release 5 in B. The phone accepted 7 and kept
6 in A. The disposable ARM64 VM exercised the browser flow with Heartbeat,
including the enrolled login gate, exact-origin and header checks, lifecycle,
log tail, resource readings and image deletion. A separate browser test
confirmed a late poll cannot undo the displayed result of a newer action.

On the handset the enrolled credentials stayed private. Over pinned SSH
the [hardware test](tests/catalog-guest.py) exercised the same manager
through its Unix socket and verified resource limits at the workload PID.
Load monitor started automatically on the second boot. The journal showed
the app starting before any management request. We disabled automatic
startup and removed the app and local image after the test. All 13 monitored
services were active with 471 MiB free in the app store and 2.5 GiB free
on shared state. HTTPS rejected unauthenticated and cross-origin requests.
Networked apps and rollback with populated app data remain untested.

### Repeat the experiment in a VM

Use the existing kernel and rootfs build environment with a current generic
image and its checksums. Run from the project root on the build laptop.

```sh
scripts/build-generic --containers
scripts/test-ab --containers
```

The [generic builder](generic/stage) fetches the reviewed dependency list
and checks standalone package signatures. The [kernel configuration](kernel/a2core-server.config)
includes ext4 file capabilities. Package resolution needs internet on the
laptop. The QEMU guest uses restricted networking and a loopback SSH
forward. The test discards its disks and keys when it exits.

The [guest test](tests/containers-guest) uses a locked service identity,
a2apps, with UID and GID 1101 and subordinate IDs 100000–165535. Keep
these IDs reserved on all container-enabled roots. It imports the guest's own ARM64
BusyBox and musl loader, uses the resulting image ID with pulls disabled
and inspects the running process through procfs and cgroup v2. The
[Quadlet configuration](https://docs.podman.io/en/latest/markdown/podman-systemd.unit.5.html)
disables its implicit network wait for this local offline image. The test
also checks the unit result after stopping. A simple sleep process as PID 1
needed a forced kill during development, so the fixture handles SIGTERM.
The same test can run on an enrolled release 6 phone. It prepares the
persistent store on first use and removes its temporary workload on exit.

### Deployment considerations

1. Build a separate signed candidate with the kernel option, verified
   packages and stable, non-overlapping [subordinate IDs](https://github.com/containers/podman/blob/main/docs/tutorials/rootless_tutorial.md).
   Verify the helpers retain their file capabilities through packaging and
   installation. Keep the enabled generators and app definitions per slot.
   For the release 7 update from A, release 6 remains the rollback target.
2. Bound app and image storage under /srv. Keep at least 768 MiB free on
   shared state for update staging and recovery. Separate durable data from
   disposable layers. Test real reboot, low disk, memory pressure, battery
   shutdown and rollback with the same data before enabling autostart.
3. Start with one trusted offline workload. For a web app, test a loopback
   port behind authenticated nginx and verify isolation during hotspot mode.
   Do not mount the operator home or engine socket into a workload. Keep
   the [Podman API](https://docs.podman.io/en/latest/markdown/podman-system-service.1.html)
   away from the web worker.
