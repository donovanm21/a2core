# Troubleshooting

| Symptom | First check |
| --- | --- |
| USB charges but Android is missing | Use a direct data cable, unlock Android and accept the USB debugging prompt. Run `./scripts/install-phone --probe` before starting an install. |
| A flash appears stuck | Keep power and USB connected. Read the phone display and [installation status](INSTALL.md#reinstall-or-recover) before taking further action. |
| Setup hotspot has no internet | Stay connected and open `https://10.42.0.1/`. Check the fingerprint on the phone. The hotspot closes while joining Wi-Fi. |
| The phone disappeared after a network change | Try the current IP on the display. After three minutes without Wi-Fi, follow [hotspot recovery](generic/README.md#wi-fi-recovery). |
| Web login repeats after enrollment | Start a new private browser session and sign in with the new credentials. Check the fingerprint again if the certificate changed. |
| SSH says “Permission denied” | Add your public key for `operator` in the [enrolled terminal](generic/README.md#web-console). The display checks the SSH listener only. |
| Charge falls while plugged in | Look for **Paused**. Review [charge limits](generic/README.md#charge-limit) if it continues falling below 80% on release 10. |
| No update is offered | Check the A/B layout, internet access, phone clock and highest staged version in [Maintenance](MAINTENANCE.md#github-releases). For releases 8–10 check the private feed. |

For a reproducible problem, [open an issue](https://github.com/donovanm21/a2core/issues)
with the model, version, image type, last successful step, expected result
and redacted error text. Leave out screenshots of enrollment, serial numbers,
IMEIs, keys, passwords and network details. Use [private reporting](SECURITY.md)
for a security concern.
