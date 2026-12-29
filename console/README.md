# A2 Core browser terminal

This guide covers the private image built from this checkout. For new phones use
the [reusable image setup guide](../generic/README.md).

Use HTTPS on the IP displayed by the phone on the provisioned Wi-Fi network. Username
`a2admin` has the same passwordless `doas` access as in SSH. Anyone with
the web password on that LAN can administer this phone. Keep it private.
The web password is independent of SSH and the Linux account.

## Credentials and certificates

The laptop stores the password in
`~/.local/share/mobile-linux/private/console/password`. The public
`fingerprint.txt` in that directory is the SHA-256 fingerprint of the
server certificate. Check it in the browser's certificate viewer before
accepting a site exception or entering credentials. Stop on a mismatch.
The local issuer is private to this project. No system trust stores are
modified. Keep the issuer and server private keys private.

The service follows the current address on the configured Wi-Fi profile
within the private /24 subnet recorded during installation. Certificate names include the installation IP
and a2core. The router may resolve the short name on some clients.
After an IP change or before the 180-day server certificate expires, run
`./scripts/install-console PHONE_IPV4` on the laptop to issue a fresh
certificate. Recheck the updated fingerprint. The script preserves the
password, issuer and server key. To rotate the password, move the
password file outside its directory before running the script again.
Reinstalling restarts the terminal and terminates its web sessions.

## Using the terminal

All logged-in clients attach to one tmux session. Closing a tab leaves
jobs running. Use **New window** to create a shell. Switch by clicking a
window in the bottom bar, or press Ctrl+B followed by N or P. Use
Shift while dragging to select text with the mouse. Use Ctrl+B then
[ for tmux scrollback and Q to leave it. Use `exit` to close a shell.
End private browsing sessions when finished on shared devices, since
browsers can cache HTTP Basic credentials. A reboot ends all shells.

## Installation and service control

From the project directory on the laptop, replace `PHONE_IPV4` with
the address on the phone's dashboard. The installer pins the active
profile UUID, saved SSID and private /24 subnet. Confirm you are on the
intended network before installing. The first command installs or
reinstalls the console. The second independently checks TLS, login
requirements and cross-origin rejection without opening a shell.

```sh
./scripts/install-console PHONE_IPV4
python3 tests/check_console.py PHONE_IPV4
```

The install script uses the signed Alpine repositories and ARM64 package
indexes configured by `scripts/prepare-rootfs`, plus this project's
pinned SSH connection. It builds the page locally from the matching
ttyd client and adds a toolbar. No third-party assets are fetched by the
browser. Re-run the installer after flashing a fresh image.

nginx binds only the current Wi-Fi IPv4 address on port 443. NetworkManager
events restart or stop the listener. ttyd listens only on a private Unix
socket. Both the page and WebSocket require the web credential. Check the
services over SSH with the following commands.

```sh
systemctl status a2core-console a2core-terminal
doas journalctl -b -u a2core-console -u a2core-terminal
# Disable the web listener and stop its shells
doas systemctl disable --now a2core-console
doas systemctl stop a2core-terminal
# Enable again
doas systemctl enable --now a2core-console
```
