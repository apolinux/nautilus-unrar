#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EXT_SOURCE="${SCRIPT_DIR}/nautilus-unrar.py"
EXT_DIR="${HOME}/.local/share/nautilus-python/extensions"
EXT_TARGET="${EXT_DIR}/nautilus-unrar.py"

echo "Installing Nautilus UnRAR extension..."

mkdir -p "${EXT_DIR}"
ln -sf "${EXT_SOURCE}" "${EXT_TARGET}"
echo "Linked ${EXT_TARGET} -> ${EXT_SOURCE}"

missing_pkgs=()

if ! python3 -c "from gi.repository import Nautilus" 2>/dev/null; then
    missing_pkgs+=("python3-nautilus")
fi

if ! command -v unrar >/dev/null 2>&1 && ! command -v unar >/dev/null 2>&1; then
    missing_pkgs+=("unrar")
fi

if [[ ${#missing_pkgs[@]} -gt 0 ]]; then
    echo ""
    echo "Missing required system package(s): ${missing_pkgs[*]}"
    if [[ "${1:-}" == "--install-deps" ]]; then
        sudo apt-get update && sudo apt-get install -y "${missing_pkgs[@]}"
    else
        echo "Run the following command to install them:"
        echo "  sudo apt update && sudo apt install ${missing_pkgs[*]}"
        echo ""
        echo "Or re-run this script with: ./install.sh --install-deps"
    fi
fi

if pgrep -x nautilus >/dev/null 2>&1; then
    echo "Restarting Nautilus..."
    nautilus -q || true
fi

echo "Done! Right-click any .rar file in Nautilus to use UnRAR."
