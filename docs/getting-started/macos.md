# macOS

dwarfAlp runs on macOS 13 (Ventura) or newer, on Apple silicon and Intel Macs. The
Control Center, Alpaca server, UDP discovery, and BLE Wi-Fi provisioning are the same
as on Windows; this page covers what differs.

> NINA is a Windows program. A Mac running dwarfAlp serves any Alpaca client on the
> same network, including NINA on a Windows PC or virtual machine: add the devices
> there using the Mac's address and port `11111`. The macOS build shares the capture
> code that was field-tested on Windows but has not had the same hardware testing.

## Install the app

1. Open the [latest dwarfAlp release](https://github.com/acocalypso/dwarfAlp/releases/latest).
2. Download `dwarfAlp-<version>-macos-arm64.dmg` (Apple silicon) or
   `dwarfAlp-<version>-macos-x86_64.dmg` (Intel).
3. Open the disk image and drag **dwarfAlp** to **Applications**.
4. Releases are not notarized by Apple. The first time, macOS refuses to open the app;
   open **System Settings → Privacy & Security**, scroll to the message about dwarfAlp,
   and choose **Open Anyway**. An app you [build yourself](#build-the-app-yourself)
   opens without this step.

Optionally verify the download first:

```bash
shasum -a 256 dwarfAlp-*-macos-*.dmg
```

Compare the result with the matching `SHA256SUMS-macos-*.txt` release file.

## Permissions macOS asks for

| Prompt | When | Needed for |
| --- | --- | --- |
| Find devices on local networks | First server start | Reaching the DWARF and answering Alpaca discovery |
| Accept incoming network connections | First server start, if the firewall is on | Alpaca clients on other computers |
| Bluetooth | First use of the **Provisioning** tab | Finding the DWARF and sending Wi-Fi settings |

If a prompt was dismissed, enable dwarfAlp under **System Settings → Privacy &
Security → Local Network** or **Bluetooth**, and under **Network → Firewall →
Options** for incoming connections.

In BLE scans macOS shows a per-Mac identifier instead of the telescope's hardware
address. That is expected; select the DWARF by name.

## Where files are kept

An application bundle is read-only, so the macOS app does not write beside itself as
the Windows executable does. Everything is in:

```text
~/Library/Application Support/dwarfAlp/
├── dwarf-alpaca.yaml      settings profile (File → Save settings profile, ⌘S)
├── .env                   optional environment overrides
└── var/
    ├── connectivity.json  provisioning result
    └── logs/              start-up and server logs
```

**File → Open data folder** opens it in Finder. Set `DWARF_ALPACA_DATA_DIR` to use a
different folder. Read
[sensitive runtime state](../user-guide/configuration.md#sensitive-runtime-state)
before sharing anything from this folder.

## Build the app yourself

Requirements: macOS 13 or newer and an internet connection. Python does not need to be
installed; the script installs [uv](https://docs.astral.sh/uv/), which downloads the
Python it needs.

Double-click **Build macOS App.command** in the repository folder, or run:

```bash
scripts/build_macos.sh
```

The result is `dist/dwarfAlp.app` and `dist/dwarfAlp-<version>-macos-<arch>.dmg`,
built for the architecture of the Mac that ran it. Options:

- `--no-dmg` skips the disk image.
- `--test` runs Ruff and pytest first.
- `CODESIGN_IDENTITY="Developer ID Application: …"` signs with the hardened runtime
  and `packaging/macos/entitlements.plist` instead of the default ad-hoc signature.

## Run from source

```bash
git clone https://github.com/acocalypso/dwarfAlp.git
cd dwarfAlp
uv sync --locked
uv run dwarf-alpaca-gui
```

When started this way, settings and `var` stay in the working folder, and the
Bluetooth prompt names the terminal application.

## Update or uninstall

Replace `dwarfAlp.app` in **Applications** to update. To uninstall, move it to the
Trash and delete `~/Library/Application Support/dwarfAlp` if you no longer want the
saved profile, connectivity state, and logs.

## Connectivity checks

```bash
curl http://127.0.0.1:11111/management/apiversions
nc -vz 192.168.88.1 9900
nc -vz 192.168.88.1 8082
nc -vz 192.168.88.1 21
```
