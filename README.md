# Nautilus UnRAR Extension

A lightweight Nautilus (GNOME Files) Python extension for extracting `.rar` archives (including multi-part `.partN.rar` and password-protected archives) directly from the right-click context menu.

## Features

Right-clicking one or more `.rar` files in Nautilus adds:
- **UnRAR Here** — extracts directly into the current directory
- **UnRAR to "\<name\>/"** (or **UnRAR Each to Separate Folder**) — extracts into a dedicated subfolder (avoiding collisions)
- **UnRAR to...** — opens a folder picker (`zenity`) to choose the destination

Additional details:
- Runs extraction in a background thread with a `zenity` progress indicator so Nautilus stays responsive
- Prompts for a password automatically if the archive is encrypted
- Sends desktop notifications via `notify-send` on completion or error
- Supports both `unrar` (RarLab) and `unar`

## Installation

1. Run the installer:
   ```bash
   ./install.sh
   ```
   Or install system dependencies (`python3-nautilus` / `unrar`) automatically:
   ```bash
   ./install.sh --install-deps
   ```
2. Restart Nautilus if it wasn't restarted automatically:
   ```bash
   nautilus -q
   ```

## Uninstallation

```bash
./uninstall.sh
```
