# Mobile Linux releases

[donovanm21/a2core](https://github.com/donovanm21/a2core) is the canonical
source for new releases. Each new image has an annotated tag on the tested
commit and a [GitHub Release](https://github.com/donovanm21/a2core/releases)
containing the signed update files. Earlier builds are listed in the
[changelog](CHANGELOG.md). Keep the private development tags local.

## Use a published release

On A/B release 11 or later, open **Maintenance → System updates**. The phone
[checks GitHub directly](MAINTENANCE.md#github-releases) and verifies the
signed manifest with its installed key. No laptop or GitHub token is needed.

### Optional laptop mirror and bootstrap for older installations

Choose the integer version from a published image tag. The examples below
use 11 for illustration. Verify that the release exists before running them.
Use a trusted public key from the original build or a previously verified
phone connection. Never bootstrap trust from the download itself.

```sh
./scripts/fetch-release 11 --pub artifacts/ab/release.pub
./scripts/serve-updates artifacts/github/release-11 --bind 192.168.1.10 --allow 192.168.1.42
```

Use the actual laptop and phone addresses. The first command needs Python
3.11+, curl and OpenSSL. It checks the signature, version, target, layout,
payload hashes and expanded root before making a new directory available.
It leaves existing downloads alone. The second command serves only the
verified bundle. Follow [phone feed setup](MAINTENANCE.md#private-https-feed)
for the local TLS certificate and URL. Select **Private HTTPS feed** on
release 11 or later. Releases 8 through 10 use that feed automatically.

## Tagging convention

- Use `vN` for the source of a signed A/B image with integer manifest version
  `N`. Record the manifest digest and, when packaged, the installer digest in
  the annotation. Git tags and device update signatures are separate.
- Use `vN.1`, `vN.2` and so on for tested source fixes on that image. These
  tags do not change the updater's version counter. Release 8 includes
  the local discovery fix from `v7.1`.
- Keep tags immutable. Use the next available number for corrections.
  Keep the corresponding bundles and installers outside Git, together with
  their checksums. Rebuilding later can change dependencies and disk UUIDs.

## Recording a release

Commit the source, tests and release notes before building. Start from a
clean checkout. Follow the [maintenance guide](MAINTENANCE.md) to build,
sign and test the image. Record the tested commit, manifest SHA-256,
installer SHA-256 if applicable, and test results. Use the same version
in the manifest, tag and release title. Tag the exact source commit that
passed verification.

## Publication checklist

1. Run the [host checks](CONTRIBUTING.md#local-checks), image checks and
   relevant VM upgrade and rollback tests. Record any hardware limitations.
2. Compare the checksums to the verified artifacts. Check redistribution
   permissions and the corresponding source for every distributed component.
3. Publish only the intended new tag from the public checkout. Create a
   draft release with `manifest.json`, `manifest.sig`, `linux.efi`,
   `board.dtb`, `initramfs.gz` and `root.gz` from the same signed bundle.
   Keep the six names unchanged. Include any reviewed installer and checksum
   as separate assets. Never attach a private image, recovery files or keys.
4. Review the draft, version, release notes, asset names and digests before
   publishing. Mark the numbered image release as **Latest** when ready for
   direct checks. Keep source-only fixes and prereleases off that channel.
   Verify the published copy using the download check above. Only then
   promote it to any private mirrors.
