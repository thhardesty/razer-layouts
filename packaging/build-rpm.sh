#!/usr/bin/env bash
# Build a local RPM for razer-layouts. Needs the 'rpm-build' package.
#   ./packaging/build-rpm.sh
# Then install it with:
#   sudo zypper install --allow-unsigned-rpm <printed path>
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VER="$(awk '/^Version:/ {print $2}' "$HERE/razer-layouts.spec")"
TOP="${HOME}/rpmbuild-razer"

command -v rpmbuild >/dev/null || {
    echo "rpmbuild missing: sudo zypper install rpm-build" >&2
    exit 1
}

mkdir -p "$TOP"/{BUILD,BUILDROOT,RPMS,SOURCES,SPECS,SRPMS}
tar --transform "s,^\.,razer-layouts-${VER}," \
    -czf "$TOP/SOURCES/razer-layouts-${VER}.tar.gz" \
    -C "$HERE" ./razer_layouts.py ./razer_layouts_gui.py ./LICENSE ./packaging

rpmbuild --define "_topdir $TOP" -ba "$HERE/razer-layouts.spec" >/dev/null

RPM="$TOP/RPMS/noarch/razer-layouts-${VER}-$(awk '/^Release:/ {print $2}' "$HERE/razer-layouts.spec").noarch.rpm"
[[ -f $RPM ]] || RPM=$(find "$TOP/RPMS" -name "razer-layouts-${VER}-*.rpm" | sort | tail -1)
echo
echo "built: $RPM"
echo "deps : $(rpm -qp --requires "$RPM" | grep -vE '^rpmlib|^/bin/sh|^/usr/bin/env' | tr '\n' ' ')"
echo
echo "install with:"
echo "  sudo zypper install --allow-unsigned-rpm \"$RPM\""
