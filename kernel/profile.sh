# shellcheck shell=bash
# Release 9 uses the LTS profile. Keep 6.15 available for older images.
case ${A2CORE_KERNEL:-6.18} in
    6.15) kernel_dir=kernel; version=6.15; release=6.15.0-a2core-server; archive=linux-$version.tar.gz ;;
    6.18) kernel_dir=lts618-board; version=6.18.71; release=$version-a2core-server; archive=linux-$version.tar.xz ;;
    *) echo 'A2CORE_KERNEL must be 6.15 or 6.18' >&2; exit 1 ;;
esac

# Python image builders use the same selection as the shell scripts.
if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    printf '%s %s\n' "$release" "$kernel_dir"
fi
