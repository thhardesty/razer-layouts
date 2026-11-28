#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 Trent Hardesty
# SPDX-License-Identifier: GPL-3.0-or-later

# Install razer-layouts into ~/.local/bin and add a desktop entry.
#   ./install.sh              install
#   ./install.sh --uninstall  remove everything this script created
set -euo pipefail

BIN="${XDG_BIN_HOME:-$HOME/.local/bin}"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

say()  { printf '%s\n' "$*"; }
warn() { printf 'warning: %s\n' "$*" >&2; }

if [[ "${1:-}" == "--uninstall" ]]; then
    rm -f "$BIN/razer-layouts" "$BIN/razer-layouts-gui" "$APPS/razer-layouts.desktop"
    command -v update-desktop-database >/dev/null && update-desktop-database "$APPS" 2>/dev/null || true
    say "removed razer-layouts (your saved settings are still in ~/.config/razer-layouts)"
    exit 0
fi

# --- dependency checks (warn only; the CLI works without PyQt6, the GUI does not)
python3 - <<'PY' || warn "python3-openrazer is missing: install it (package 'python3-openrazer')"
import openrazer.client
PY
python3 - <<'PY' || warn "PyQt6 is missing: the GUI needs it (package 'python3-pyqt6' / 'python3-PyQt6'). The CLI will still work."
import PyQt6.QtWidgets
PY
if ! pgrep -f '[o]penrazer-daemon' >/dev/null 2>&1; then
    warn "openrazer-daemon is not running: start it with 'systemctl --user start openrazer-daemon'"
fi

# --- install
if pgrep -f '[r]azer-layouts-gui' >/dev/null 2>&1; then
    warn "razer-layouts-gui is running: restart it (or quit it from the tray) to pick up the new code"
fi
mkdir -p "$BIN" "$APPS"
install -m 0755 "$HERE/razer_layouts.py"     "$BIN/razer-layouts"
install -m 0755 "$HERE/razer_layouts_gui.py" "$BIN/razer-layouts-gui"
sed "s|@BIN@|$BIN|g" "$HERE/razer-layouts.desktop.in" > "$APPS/razer-layouts.desktop"
chmod 0644 "$APPS/razer-layouts.desktop"

command -v update-desktop-database >/dev/null && update-desktop-database "$APPS" 2>/dev/null || true
command -v kbuildsycoca6        >/dev/null && kbuildsycoca6        >/dev/null 2>&1 || true

say "installed:"
say "  $BIN/razer-layouts"
say "  $BIN/razer-layouts-gui"
say "  $APPS/razer-layouts.desktop"
case ":$PATH:" in
    *":$BIN:"*) say ""; say "run 'razer-layouts-gui', or find \"Razer Layouts\" in your app menu." ;;
    *) warn "$BIN is not on your PATH -- add it to use the commands by name." ;;
esac
