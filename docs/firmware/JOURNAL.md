# Investigation journal

## 2026-11-30

- Draco dual conversion gain, bright indoor scene at gain 0: HCG/LCG ratio 5.87
  (p10–p90 5.80–5.95). The main FITS is a 12-bit blend (about 0.82 HCG + 0.20 scaled
  LCG) that clips at 4092 with HCG; at 1 s it equals the clipped HCG while `_LCG`
  still holds the highlights. A linear 16-bit merge would add about 2.5 stops. See the
  [Draco guide](../user-guide/draco.md#dual-conversion-gain-measured-2026-11-30).
- dwarfAlp 0.3.1 adds the opt-in HCG/LCG merge; live 1 s frame: 14,755 median /
  17,162 max ADU delivered instead of a clipped 4092.
- Frames whose on-device stacking fails are renamed `failed_…`; they are not deleted.
- Once, right after a session ended, the Draco refused astronomy mode (code -8,
  mode 0); the next start succeeded.
- Draco system OTA `draco-sys-ota-prd-v20261111a.pkg` (639 MB, MD5 matches the API)
  is a 7z envelope (`format_version` 7, `security_profile` `package-auth-otp-v1`):
  `assets.xz` and `metadata.xz` are AES-256-GCM encrypted, the content key is wrapped
  with an RK3576 OTP key (`rk3576-d3max-otpkey0-g00`) and the manifest is RSA-PSS
  signed. Not decryptable offline; not attempted further. The firmware API now
  also requires `appRollbackIndex` and `sysRollbackIndex`.
- Guiding in the DWARFLAB 3.4.5 app: notification 15312 `CMD_NOTIFY_STATE_ASTRO_GUIDE`
  (`AstroGuideState`, statuses 0–7) and snapshot 16405 field 12 `astro_state_info`.
  No RA/Dec error, RMS or star position exists in the protocol; the app only shows
  the status. App 3.4.6 could not be downloaded automatically (APKPure 403).

## 2026-11-29

- First hardware session with a Draco SHO Edition (application 1.1.0.134, system
  20261111a, WebSocket major/minor 2/10 in `getDefaultParamsConfig`, device id 6).
- BLE: the SHO advertises `000DAF07-…`; the app's UUID table is indexed by
  `DeviceType` ordinal (DAF6 = Draco Standard, 000DAF07 = Draco SHO).
- Raw capture folders are `Draco_RAW_TELE_…`; each frame is stored fused plus as
  unfused `_HCG` / `_LCG` channels (`shotsInfo.json`: `dcgUnfused: true`). FITS:
  4096 x 3072, `XPIXSZ` 2.394, `BAYERPAT` BGGR, `ROLLPOS` = roll motor angle.
- Module 18 (`MODULE_DEVICE`): 17000 lens defog and 17001 auto cooling take
  `state` 0/1, answer `ComResponse`, and broadcast 15301 / 15302.
- Step motor 0 is the camera roll axis: 14011 reads its angle, 14001 `RUN_TO`
  moves it (about 1.5 deg/s) and answers when done. A 400 degree target was
  accepted, so the firmware has no range check. Motors 1/2 answer 14011 with -14520.
- Filter changes via param 16703 take 1–2 s on the physical wheel (DWARF 3: instant).
- `ReqGotoDSO` with `rotation` answered `CODE_ASTRO_GOTO_FAILED` in daylight without
  calibration; GoTo rotation remains to be checked under the sky.

## 2026-11-26

- Acquired Draco application OTA 1.1.0.134 and prerequisite system OTA
  20261111a. Verified the downloaded sizes, hashes, and manifest signatures
  against the bundled certificate. Compared DWARFLAB Android 3.4.6 build 807
  against the earlier camera parameter tables. The
  [Draco release analysis](../site/draco.html#latest-update) records the
  findings and the scope of the encrypted packages.
- Promoted the Draco observations to the [public research reference](../site/draco.html)
  after comparing the 3.4.1 and 3.4.3 APK resources and checking the 3.4.1 model and
  workflow code. Draco firmware and device behavior remain unverified.

## 2026-08-31

- Proved an end-to-end raw acquisition path by streaming the 32 KiB environment
  partition over a dedicated TCP connection and matching the device/local MD5.
- Acquired p1-p9 from the authorized live Mini. Seven static/system partitions
  matched independent source hashes; OEM and userdata were retained as
  exact-sized live snapshots because their mounted filesystems changed during
  verification. The 56.9 GB user-media partition was intentionally excluded.
- Preserved original images and performed journal recovery/`e2fsck` only on
  disposable working copies. Extracted 4,021 rootfs, 301 OEM, and 188 userdata
  files locally; private state and images remain ignored and unpublished.
- Identified signed Rockchip FIT images: U-Boot includes ATF, OP-TEE, U-Boot,
  an MCU/loadable, and DTB; boot contains kernel/DTB/resource; recovery adds a
  ramdisk. FIT metadata uses SHA-256/RSA-2048 and names RV1106G EVB1 V10.
- Resolved the complete BusyBox startup chain from `/etc/inittab` through `rcS`,
  `S21appinit`, OEM `RkLunch.sh`, and `/userdata/run.sh`.
- Confirmed that live `bilbo`, `bilbo_upgrade`, astrometry tools, MCU payloads,
  and models are byte-identical to the 1.1.3.2 update bundle despite the factory
  ledger reporting 1.1.3.6. Classified the diagnostic ZIPs/Telnet hook as
  user-generated artifacts rather than manufacturer evidence.
- Opened the acquired WCDB/SQLite database read-only. It passes
  `PRAGMA quick_check`; published analysis is limited to schema, counts, and
  non-secret parameters. `param_type` 0/1/2 maps to default, saved, and current
  runtime layers, and mode 1000 is `CURRENT_MODE`.
- Traced the one-click DSO goto sequence in retained Bilbo logs. Error `-14511`
  follows `StepMotor 3 need reset` and is a focus-stepper reset failure, not a
  plate-solving response.
- Loaded and linked all 32 direct/transitive `bilbo_s` dependencies in Ghidra;
  missing-project links fell from five to zero. ARM TLS and runtime-copy
  relocation warnings remain tool limitations rather than absent firmware.
- Added targeted Ghidra export and decompiled 92 calibration/goto/capture
  functions with no failures. Recovered bounded plate-solve retries, camera
  recovery, alternate yaw search, the `15256`/`15262` success pair, terminal
  `-11504`, and direct-goto `-11511` behavior.
- Updated DwarfAlp to recover from firmware `-11511` by invalidating its stale
  calibration assumption and switching to one-click calibration+goto `11013`.

## 2026-08-30

- Used the diagnostic shell for a read-only live Mini
  inspection. Confirmed the RV1106G EVB1 V10 board, 185,916 KiB RAM, ten eMMC
  partitions, BusyBox/SysV startup, and live IMX662@0x1a plus OS02K10@0x21
  device-tree attachments. User media and database row values were excluded.
- Confirmed live process/socket ownership. Bilbo binds TCP/UDP 9900, HTTP 8082,
  raw-JPEG HTTP 8085, JPEG guide-stream TCP 8092, RTSP 554, and a loopback-only
  TCP 3893 service. SSH listens on 54227 rather than the default port 22.
- Inspected schema strings only from the live WCDB database, resolving the exact
  astronomy/FITS/stack/mosaic/calibration/settings/schedule table columns.
- Queried the live, read-only shooting catalogue. Mode 2 exposes Astro/Duo-Band
  on camera 0, tele exposures through 180 seconds, wide exposures through 30
  seconds, astronomy gain 40-240, stack count 1-999, mosaic count 1-249, and
  enabled auto-calibration. Supported modes require GET; parameter details use
  POST.
- Resolved update error `-10` as a version mismatch from the device log. The
  diagnostic patch advanced the installer ledger to 1.1.3.6, while Bilbo,
  `bilbo_upgrade`, and the embedded default configuration remain byte-identical
  to and report the supplied 1.1.3.2 payload.
- Added a network-disabled, read-only-at-runtime Docker analysis environment
  with pinned JADX 1.5.6, apktool 3.0.3, and Ghidra 12.1.3.
- Decompiled all APK splits. JADX recovered 24,530 Java files; 330 individual
  methods failed to decompile, with the remaining partial result preserved.
- Recovered the complete exposure-code lookup (0 through sparse value 174),
  device-specific ranges, device IDs, and logical filter enum from APK 3.4.1.
- Confirmed that normal live-stacking start serializes filter/force-start while
  the remaining capture parameters are set separately; calibration-frame start
  carries its parameters in the request itself.
- Decompiled all 935 functions in `bilbo_upgrade`. Its manifest workflow uses
  per-file MD5 comparison; no public-key verification call was found inside
  this updater. Authentication by an outer `bilbo` stage remains unresolved.
- Traced `bilbo`'s SHA-256/RSA verifier to cloud-activation message handlers,
  correcting the earlier unsupported assumption that the routine belonged to
  firmware-update verification.
- Completed targeted string-xref/caller triage of the much larger `bilbo`
  service: 353 high-value functions selected, 344 exported, and nine oversized
  functions timed out. The generated C-like output is intentionally ignored
  and not published.
- Resolved the 1.1.3.2 FITS-list ambiguity: `bilbo` registers
  `POST /album/astro/fitsList`; the neighboring delete route, not `fitsList`,
  uses DELETE.
- Confirmed `bilbo` bind constants for the WebSocket (9900), HTTP API (8082),
  JPEG service (8092), and RTSP service (554).
- Repaired the APK extractor for current JADX enum syntax and package-directory
  prefixes. The complete registry is 356 commands and 137 response codes; 14
  previously missed error states were added to the canonical protocol.
- Added a whole-program Ghidra inventory of functions, imports, memory blocks,
  strings/xrefs, and call edges, complementing the targeted and near-full
  decompilation attempts without publishing vendor method bodies.
- Consolidated `bilbo` startup, services, persistence, calibration/tracking,
  capture/FITS, and updater architecture in `17-bilbo-internals.md`.
- Moved DRACO-specific observations to an explicitly ignored local-only note.

## 2026-08-26

- Inspected repository and dirty state before edits; preserved the untracked
  `firmware/` artifact and avoided commits/pushes.
- Identified the sole original artifact, calculated its SHA-256, validated the
  ZIP, and extracted it with traversal checks into an ignored analysis tree.
- Generated a 43-file hash/type/entropy inventory.
- Used WSL Linux tools and an unprivileged extracted ARM binutils package for
  static ELF inspection; no firmware executable was run.
- Established ARMv7 hard-float/uClibc, Linux 5.10.160 module ABI, camera sensors,
  startup/services, USB behavior, media storage, and major libraries.
- Classified the motor payload as an opaque near-random container and the RGB
  payload as high-confidence 8051-compatible code from its initial instruction
  stream; neither was executed.
- Recovered 16 exact protobuf descriptors byte-for-byte from `bilbo`; retained a
  descriptor set and structured JSON with hashes/offsets.
- Compared the exact task-center schema to DwarfAlp and replaced the provisional
  command `16405` blob decoder with a typed, backward-compatible state subset.
- Added mocked state-decoding tests; focused test suite passed (75 tests).
- Context7 supplied current Ghidra headless documentation. Binwalk was not
  resolvable there; conventional file/archive tools were sufficient.

## Deferred

- Dynamic/QEMU analysis remains unjustified: exact descriptors, full static
  inventories, and targeted decompilation answer the high-value interoperability
  questions without executing a privileged hardware-control service.
