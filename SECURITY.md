# Security

## Reporting a problem

Contact the repository owner privately. Use **Security → Report a vulnerability**
on [GitHub](https://github.com/donovanm21/a2core/security) if the option is
available. Otherwise ask the maintainer for a private channel without disclosing
the issue. Keep sensitive details out of public issues, pull requests and logs.

Include the affected release or commit, image profile, impact and the smallest
reproduction using synthetic data. Omit credentials, device identifiers,
network names, private keys, setup codes and raw disk images.

## Deployment boundaries

- Use a trusted local network. Keep the terminal and SSH off the public
  internet. Console users share a terminal and can administer the phone.
- Verify the HTTPS fingerprint on the phone before entering credentials.
  For lost access, remove affected SSH keys, change the web login and end
  active sessions. See [security checks](MAINTENANCE.md#security-and-patch-review).
- The [A/B updater](MAINTENANCE.md#ab-releases-and-rollback) trusts the public
  key installed on the phone. GitHub hosts releases. A Git tag alone cannot
  authorize a device update. Protect the private signing key offline.
- Keep backups of shared state private. Switching slots leaves credentials
  and application data in place. The current design has no hardware-backed
  rollback protection or automated key rotation.

The port is experimental. Package audits and the local security timer do
not install security updates. Review the kernel, firmware, bootloader,
packages and web assets when preparing a release.
