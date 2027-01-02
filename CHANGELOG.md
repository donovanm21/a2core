# Mobile Linux changelog

[GitHub Releases](https://github.com/donovanm21/a2core/releases) · [Release procedure](RELEASES.md)

## Release 13

- Build the SM-A260F release with the [full profile](BUILD.md#build-profiles).
  It includes rootless Podman, web container management, browser updates
  and automatic fuel-gauge switching. The 80% and 98% charge limits remain in place.
- Select components for downstream builds with presets, TOML or command-line
  flags. The installer and signed update manifest record the selection.
- Once installed, the updater checks for matching features before staging
  a new release. Manual signed updates and rollback remain available on all
  A/B profiles.

## Release 12

- Add automatic current-mode measurement during verified USB charge holds on
  the SM-A260F. Return to voltage mode at 4.08 V with an independent timeout
  and readback checks. The 98% pause and below-80% restart are unchanged.
- Refresh the A/B root filesystem with signed packages including the Alpine
  musl 1.2.6-r9 update. Keep the release 11 board kernel and device tree.

## Release 11

- Maintenance checks GitHub Releases directly on A/B phones. Download stages
  the verified update. Download + upgrade also reboots after readback.
- Configured private feeds remain selectable. The client rejects changed
  offers, unexpected asset redirects and mismatched signed versions.
- Added the offline [illustrated guide](docs/index.html), build instructions,
  hardware diagnostics and contributor documentation.
- Added a host command to verify numbered GitHub release downloads before
  serving them over the private HTTPS feed.

## Development history

The public repository starts with a snapshot based on release 10. The
earlier tags and deployment records remain in the private development
repository. These entries describe that history and do not imply public
downloads. Releases before 7 predate the first source snapshot.

| Private tag | A/B version | Contents |
| --- | --- | --- |
| `v10` | 10 | Pause charging at 98% and resume below 80%. Check both thresholds before accepting the trial. Update the GPU supply, clock, wake interrupt and Wi-Fi ARP handling on Linux 6.18.71. |
| `v9` | 9 | Linux 6.18.71 LTS with matching board drivers and modules. First release offered to release 8 through the private HTTPS feed. |
| `v8` | 8 | Signed pull updates in Maintenance, with staging for next boot or immediate restart. Includes the mDNS fix and container controls. Uses 6.15.0-a2core-server. The 6.18 LTS build is opt-in for testing. |
| `v7.1` | 7 with a local fix | Refresh the phone's IPv4 mDNS announcement every minute on the saved Wi-Fi network. Applied to the test phone. The release 7 installer is unchanged. |
| `v7` | 7 | Rootless container management in the web console. The first Git baseline was reconstructed and checked against the signed image, the packaged guide and the saved Wi-Fi source. |
