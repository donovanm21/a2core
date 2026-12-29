# shellcheck shell=bash
# Shared by the full and standalone device tree builds.
# Versions and SHA-512 sums from linux-postmarketos-exynos7870 6.15-r6
# in pmaports 1c42a1c1de98a0f5261f3084bd9346a23cb97a33.
source "$(dirname "${BASH_SOURCE[0]}")/profile.sh"
rev=5686e3b545bd34e80ec6e73604b8819d10e52a2c
cache="${XDG_CACHE_HOME:-$HOME/.cache}/mobile-linux/a2-build"
mkdir -p "$cache"
cd "$cache" || exit 1
cache=$PWD
work=$(mktemp -d "$cache/build.XXXXXXXX")
trap 'rm -rf "$work"' EXIT

fetch() {
    local name=$1 url=$2 digest=$3
    if [[ ! -f $name ]]; then
        curl -fsSL --retry 2 "$url" -o "$work/$name"
        printf '%s  %s\n' "$digest" "$work/$name" | sha512sum -c -
        mv "$work/$name" "$name"
    else
        printf '%s  %s\n' "$digest" "$name" | sha512sum -c -
    fi
}

if [[ $version == 6.15 ]]; then
    digest=a12a16c08c8867397c69c8eeb5a1a9195253cbcce8d0a9cc731c24d027d79040a9d2b598bcc2c6fca0f4a1f019216e652d2fc1a00025b15c064b7165a61ee9c3
else
    digest=fbff71ff67471d02adabc31b7a3c4a58505b83863aff76ab2d57b6a4b592c3aa6ec968b2c6e97020e953366b569ea55309dd636a388e95f6e80e4a52b039941a
fi
fetch "$archive" "https://cdn.kernel.org/pub/linux/kernel/v6.x/$archive" "$digest"
fetch "patches-$rev.tar.gz" \
    "https://gitlab.com/exynos7870-mainline/mainline-patches/-/archive/$rev/mainline-patches-$rev.tar.gz" \
    6ae251c24451851480a44f754cc1c7d07aef698c177b850c5f45f7018c767803c4609add27e5d9a747140e692180ad76f057e471cf0d3038e05050e40d8ea6db
