# Contributing to Mobile Linux

Use [donovanm21/a2core](https://github.com/donovanm21/a2core) as the source
for new work. Start from `main`, make a focused change and include a test
for the behavior you changed. Check [support](SUPPORT.md) for bug reports
and [security](SECURITY.md) for sensitive issues.

## Local checks

From the repository root on Linux, use Python 3.11+, OpenSSL, NetworkManager
with offline `nmcli`, time zone data and a native C compiler. The tests use
temporary files, simulated USB tools and loopback connections.

```bash
python3 -B -m unittest discover -s tests
(
    set -eu
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    for test in controls charger gauge_cycle; do
        gcc -std=gnu11 -Wall -Wextra -Werror "tests/test_$test.c" -o "$tmp/$test"
        "$tmp/$test"
    done
)
git diff --check
```

Some negative tests print simulated power-off requests and signature failures.
Check the final test result. No phone is needed.

## Integration checks

Use a [prepared build host](BUILD.md#reusable-image) for these checks.

| Change | Test |
| --- | --- |
| Generic image or first boot | `python3 tests/check_generic_artifact.py`, `./scripts/test-generic` |
| Internal boot or Wi-Fi | `./scripts/test-generic --internal` or `./scripts/test-generic --radio` |
| A/B updates | `./scripts/test-ab`, [pull and rollback tests](MAINTENANCE.md#private-https-feed) |
| Optional apps | [Container checks](containers/README.md#build-and-test) |

For a UI change, check a narrow screen and a desktop browser. Update the
[illustrated guide](docs/index.html) with fictional data. After changing the
PNGs in `docs/images/`, run `./scripts/embed-guide-images` and include the
updated HTML. Verify with `./scripts/embed-guide-images --check`.

In your change
description include the affected build profile, tests run, remaining hardware
checks and any effect on stored data or rollback. Follow the
[code of conduct](CODE_OF_CONDUCT.md).
