# DWARF Draco (Standard and SHO Edition)

dwarfAlp supports both Draco editions (since 0.3.0; optional HDR merge since 0.3.1, guiding status tab since 0.3.2). They share optics, camera, mount and
protocol and differ only in the filter wheel, so dwarfAlp has two profiles:

| Profile id | Edition | Filter wheel in Alpaca | BLE service UUID |
| --- | --- | --- | --- |
| `draco` | Draco Standard | Astro, HO | `0000DAF6-0000-1000-8000-00805F9B34FB` |
| `dracosho` | Draco SHO Edition | Astro, HO, SO | `000DAF07-0000-1000-8000-00805F9B34FB` |

Select **DWARF Draco** or **DWARF Draco SHO** in the Control Center. The BLE name
(`Draco_XXXXXX`) does not reveal the edition; the advertised service UUID does, and
the Provisioning tab uses it to pick the right profile automatically.

## Alpaca devices

| Device | What it controls |
| --- | --- |
| Telescope | Mount slews (GoTo with the Draco's own calibration) and manual axis moves |
| Camera | Tele camera raw FITS, gain 0–240, exposures up to 500 s, `CoolerOn` |
| Focuser | Tele focus motor (absolute steps) |
| Filter Wheel | Physical filter wheel (edition specific, see above) |
| Rotator | Camera roll axis (field rotator), used for framing |
| Switch ("Power") | 0 Dew heater, 1 Sensor cooling, 2 Sensor temperature (read-only) |

### Camera

Raw astronomy FITS from firmware 1.1.0.134 are **4096 × 3072**, 16-bit containers
holding 12-bit data, **2.394 µm** pixels, Bayer **BGGR** (`BayerOffsetX/Y` = 1/1),
focal length 340 mm, aperture 90 mm. Only 1×1 binning is offered.

The Draco uses dual conversion gain and writes every frame three times: the fused
frame (`…_16C.fits`) plus the unfused `…_HCG.fits` and `…_LCG.fits` channels. dwarfAlp
delivers only the fused frame, which is the one carrying the selected filter.
Capture folders are named `Draco_RAW_TELE_…` instead of `DWARF_RAW_TELE_…`.

#### Dual conversion gain (measured 2026-11-30)

Bright indoor test at gain 0 (black level 256, 12-bit):

| Exposure | Main file | `_HCG` | `_LCG` |
| --- | --- | --- | --- |
| 0.2 s | median 3503, max 4092 | median 3496, max 4092 | median 812, max 928 |
| 1 s | 4092 everywhere (clipped) | 4092 everywhere (clipped) | median 2912, max 3416 |

- HCG / LCG signal ratio above black is **5.87** (p10–p90 5.80–5.95, 6.3 Mpx).
- Below saturation the main file fits `0.82 x HCG + 0.20 x (LCG x 5.87)` to within
  the noise: the firmware blends both channels but keeps a 12-bit result that clips
  at 4092 together with HCG. At 1 s the main file equals the clipped HCG exactly,
  although the LCG file still holds the highlights.
- A linear merge (HCG below saturation, LCG x 5.87 above) would span up to about
  (4092 - 256) x 5.87 + 256 ≈ 22,800 ADU, about 2.5 stops more than the 12-bit file.
  By default dwarfAlp delivers the firmware's main file.

#### Optional HDR merge

Enable **Draco HDR merge (HCG + LCG)** on the Control Center's capture settings (or
set `draco_hdr_merge: true`). For every frame dwarfAlp then downloads the `_HCG` and
`_LCG` files as well and merges them linearly:

- below 80 % of the HCG range the frame is the HCG channel, bit for bit;
- above 95 % it is `256 + (LCG - 256) x ratio`, cross-faded in between;
- the ratio is estimated per frame when enough pixels are well exposed in both
  channels, otherwise the measured 5.87 is used (`draco_dcg_ratio` fixes it);
- `MaxADU` becomes 65535; the black level stays 256 (`draco_dcg_black_level`).

On the 1 s test frame above, NINA received median 14,755 / max 17,162 ADU instead of a
uniform 4092. Each frame costs about 50 MB of extra Wi-Fi transfer and a few seconds.
If a channel file cannot be read, dwarfAlp falls back to the main file and logs
`dwarf.camera.dcg_merge_failed`. The ratio was measured at gain 0; at other gains it
is re-estimated per frame where possible. Take flats and darks with the same setting
as the lights.

`CCDTemperature` is the tele sensor (CMOS) temperature; the Draco also reports wide
and guide sensor temperatures, which are ignored for the imaging camera.

### Cooling and dew heater

The Draco has an automatic sensor cooler and a lens defog (dew) heater, both simple
on/off switches in the firmware (`CMD_DEVICE_AUTO_COOLING` 17001 and
`CMD_DEVICE_LENS_DEFOG` 17000 on module 18).

- **Camera `CoolerOn`** turns automatic cooling on or off. There is no temperature
  set-point and no cooler power reading, so `CanSetCCDTemperature` and
  `CanGetCoolerPower` are false.
- **Switch device**: switch 0 is the dew heater, switch 1 the same cooling switch,
  switch 2 a read-only gauge with the sensor temperature. In NINA, add the Switch
  ("DWARF Draco … Power") under *Equipment → Switch* to toggle them.

State changes made in the DWARFLAB app are picked up from the Draco's notifications.

### Rotator and framing

The Draco rotates the tele camera on its roll axis (step motor 0). dwarfAlp drives it
directly and reads the angle back from the Draco, so `MechanicalPosition` is the real
motor angle (the same value the firmware writes as `ROLLPOS` in each FITS header).

- The firmware does **not** limit the roll target, so dwarfAlp refuses mechanical
  targets outside a safety envelope of 0–180° (`draco_roll_min_deg` /
  `draco_roll_max_deg`). The DWARFLAB app itself only offers ±90° frame rotation.
- The roll axis covers 180°, so a requested sky angle that cannot be reached is
  driven to its 180° equivalent (same framing, upside down); `Position` then reports
  the angle really reached.
- In NINA set *Options → Equipment → Rotator → Range type* to **Half** so that it
  accepts the 180° equivalent after plate solving.
- Framing: in NINA's Framing Assistant set the rotation, then use **Slew, center and
  rotate**. NINA plate-solves, `Sync`s the rotator and moves it to the frame angle.

### Filters

| Filter | Firmware value | Standard | SHO |
| --- | :---: | :---: | :---: |
| Astro | 1 | ✓ | ✓ |
| HO (Hα + O III) | 2 | ✓ | ✓ |
| SO (S II + O III) | 4 | – | ✓ |

Value 3 is the dark position (used by the Draco's dark-frame workflow) and 5 is the
app's combined SHO mode (alternating captures through HO and SO); neither is a
single filter, so neither is offered to Alpaca clients. A filter change turns the
physical wheel and is confirmed by the Draco in about 1–2 s.

### Guiding

The Draco guides by itself with its monochrome guide camera while it captures in its
astro workflow. NINA needs no guider: choose **No Guider**. dwarfAlp does not expose
the guide camera as an Alpaca device.

The firmware reports only the guiding **status**, not RA/Dec errors, so a PHD2-style
error graph is not possible. Analysis of the DWARFLAB 3.4.5 Android app (2026-11-30):

| Source | Content |
| --- | --- |
| Notification 15312 `CMD_NOTIFY_STATE_ASTRO_GUIDE` | `AstroGuideState { state }` |
| Snapshot 16405, field 12 `astro_state_info` | `AstroStateInfo { astro_guide_state }` |

| Status | Meaning |
| :---: | --- |
| 0 | Selecting guide star |
| 1 | Guiding |
| 2 | Protecting |
| 3 | Star lost |
| 4 | Dithering |
| 5 | Capturing guide dark |
| 6 | Idle |
| 7 | Paused |

The app itself shows only this status. The app also registers guide-camera exposure
and gain (16900–16903) and guide-focus commands; dwarfAlp does not use them. The
system OTA package (`draco-sys-ota-prd-v20261111a.pkg`) is AES-256-GCM encrypted
with a device-bound key, so the firmware could not be inspected for further guide data.

The Control Center's **Draco guiding** tab shows the current status, a timeline with
one lane per status, the share of time spent guiding, and the number of lost stars
and dithers. The Activity log reports a lost and a recovered guide star. The history
is kept by the running server and can be read by other tools at
`GET /dwarf/v1/draco/guiding` (`POST /dwarf/v1/draco/guiding/reset` clears it).

## Verification (2026-11-29)

Tested on a Draco SHO Edition, application firmware 1.1.0.134, system 20261111a:

| Area | Result |
| --- | --- |
| BLE identity | Advertises `000DAF07` (SHO), name `Draco_7406C0` |
| Camera | 1 ms / gain 0 frames delivered through Alpaca ImageBytes, 4096 × 3072 |
| Filters | Astro, HO and SO selected; file names and FITS `FILTER` match |
| Dew heater, cooling | Switched on/off; firmware state read back and notifications received |
| Rotator | Absolute, relative and sync moves; angle read back within 0.001° |
| Mount | Both axes moved and returned (checked with the Draco's own IMU) |
| Focuser | Moved out and back with live position notifications |

Not yet verified under the night sky: the Draco's plate-solving calibration and
GoTo (daylight calibration fails as expected, `CODE_ASTRO_GOTO_FAILED`), long
exposures, NINA autofocus, and the guiding status messages (decoded from the app,
not yet received from the device). The roll axis was moved between 92° and 126° only;
the 0–180° envelope ends have not been driven.
