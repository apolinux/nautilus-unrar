#!/usr/bin/env bash
set -euo pipefail

EXT_TARGET="${HOME}/.local/share/nautilus-python/extensions/nautilus-unrar.py"

if [[ -L "${EXT_TARGET}" || -f "${EXT_TARGET}" ]]; then
    rm -f "${EXT_TARGET}"
    echo "Removed ${EXT_TARGET}"
else
    echo "Extension not found at ${EXT_TARGET}"
fi

if pgrep -x nautilus >/dev/null 2>&1; then
    echo "Restarting Nautilus..."
    nautilus -q || true
fi

echo "Uninstalled Nautilus UnRAR extension."
