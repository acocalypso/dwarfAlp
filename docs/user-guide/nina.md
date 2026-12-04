# Connect NINA

Start dwarfAlp before NINA. Both applications must remain running, and the PC firewall
must allow Alpaca HTTP and UDP discovery on the private network.

```text
Start dwarfAlp -> confirm server -> open NINA -> scan Alpaca devices
                -> add equipment -> connect -> run an attended test
```

## Discover the devices

1. In the Control Center, select the correct model and start the server.
2. Confirm that <http://127.0.0.1:11111/management/apiversions> returns JSON.
3. Open NINA and the equipment options for the profile you want to use.
4. Scan for ASCOM Alpaca devices. Select the entries named for your DWARF model and
   server address.
5. If discovery is blocked, add the devices using the Windows PC address and port
   `11111`, not the telescope's own IP. See [troubleshooting](troubleshooting.md).

## Add equipment

Add and connect the devices in this order:

1. **Camera** — choose `<model> Camera` as device number `0`.
2. **Telescope** — choose `<model> Telescope` as device number `0`.
3. **Focuser** — choose `<model> Focuser` as device number `0`.
4. **Filter wheel** — add it for DWARF 3, DWARF mini, or Draco. DWARF 2 correctly
   advertises no filter wheel.
5. **Rotator** (Draco only) — choose `<model> Rotator` and set *Options → Equipment →
   Rotator → Range type* to **Half**; the Draco roll axis covers 180°.
6. **Switch** (Draco only) — choose `<model> Power` for the dew heater and sensor
   cooling. The camera's cooler toggle controls the same cooling.

![NINA camera connection](../../images/Setup/4.jpg)

![NINA filter wheel connection](../../images/Setup/5.jpg)

![NINA focuser connection](../../images/Setup/6.jpg)

![NINA telescope connection](../../images/Setup/7.jpg)

Save the NINA equipment profile after every required device connects. Select **No
Guider** unless a separate guider is actually present; dwarfAlp does not expose a
guider. A Draco guides by itself with its own guide camera; its guiding status is
shown in the Control Center's **Draco guiding** tab (see the
[Draco guide](draco.md#guiding)).

## First safe test

1. Close the official DWARFLAB app so it cannot retain the master lock.
2. Query the filter list and choose a valid filter where applicable.
3. For DWARF 3, set **Options → Equipment → Camera → Camera Timeout** to **180 s**
   before testing. The scope can spend 60 seconds preparing the first exposure of
   an astronomy session. A filter or exposure change can also require the preceding
   session to finish before the countdown begins. DwarfAlp uses 1×1 binning for
   DWARF 3 astronomy exposures.
4. In daylight, DWARF 2/3 require a millisecond exposure and low gain to avoid a
   constant saturated frame. At night, begin with a short attended astronomy exposure.
5. Wait for NINA to report that the image is ready and display the downloaded FITS.
6. Take a second exposure at the same settings, then change the exposure time and
   take another frame to check that the camera can start a new session.

![A captured image in NINA](../../images/Setup/8.png)

## Slewing and calibration

The first uncalibrated deep-sky slew can trigger autofocus, plate-solving calibration,
and then GoTo on the DWARF. Accurate observing coordinates are required. The process
can take several attempts and can move the telescope; keep it attended. Later slews
use ordinary GoTo while calibration remains valid.

With a Draco, use the Framing Assistant's **Slew, center and rotate** to frame a
target at a chosen angle: NINA solves, syncs the rotator, and turns the camera. See
the [Draco guide](draco.md#rotator-and-framing).

NINA's Alpaca coordinate-slew method does not include a target name. When the local
NINA sky-atlas database can be matched, dwarfAlp sends its catalogue name; otherwise
the DWARF receives `Custom` without affecting the coordinates.
