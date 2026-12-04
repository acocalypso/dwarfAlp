from __future__ import annotations

from dataclasses import dataclass

from .config.settings import Settings, normalize_dwarf_device_model


# Gain and exposure limits follow the DWARFLAB app's astro settings (checked
# 2026-11-23): gain 40-240 in steps of 10 on every model; longest exposure
# DWARF 2 15 s, DWARF 3 120 s, DWARF mini 180 s.
@dataclass(frozen=True)
class CameraProfile:
    name: str
    resolution_x: int
    resolution_y: int
    bits_per_pixel: int
    ad_converter_bits: int
    max_binning: int
    pixel_size_um: float
    min_gain_db: float
    max_gain_db: float
    min_exposure_s: float
    max_exposure_s: float
    electrons_per_adu: tuple[float, ...]
    full_well_capacity_e: tuple[float, ...]
    raw_format: str
    bayer_pattern: str


@dataclass(frozen=True)
class ProtocolProfile:
    """Wire-level defaults observed for a device protocol family."""

    family: str
    ws_major_version: int
    ws_minor_version: int
    ws_device_id: int
    camera_commands: str
    focus_commands: str
    supports_runtime_discovery: bool


@dataclass(frozen=True)
class CaptureCapabilities:
    """Capture behavior the driver can honestly implement for a profile."""

    default_workflow: str
    supports_astro_workflow: bool
    supports_direct_photo: bool
    supports_fits: bool
    supports_binning: bool
    supports_frame_count: bool
    supports_progress_notifications: bool
    supports_observation_notifications: bool
    supports_stop: bool
    supports_abort: bool
    raw_folder_prefix: str = "DWARF_RAW_"
    preparation_allowance_s: float = 0.0
    configure_alpaca_exposure_in_background: bool = False
    reapply_during_transfer: bool = False
    retry_busy_mode_switch: bool = False
    restore_live_view: bool = True


@dataclass(frozen=True)
class FilterCapabilities:
    labels: tuple[str, ...]
    firmware_indices: tuple[int, ...]
    control_path: str
    runtime_discovery: bool


@dataclass(frozen=True)
class DeviceProfile:
    model_id: str
    display_name: str
    ws_client_id: str
    has_filterwheel: bool
    camera: CameraProfile
    protocol: ProtocolProfile
    capture: CaptureCapabilities
    filters: FilterCapabilities
    # Telephoto optics, reported to ASCOM clients by the telescope driver.
    focal_length_mm: float = 150.0
    aperture_mm: float = 35.0
    # Draco-class hardware: field rotation applied with GoTo, automatic sensor
    # cooling and a lens defog (dew) heater.
    has_rotator: bool = False
    has_cooler: bool = False
    has_dew_heater: bool = False

    @property
    def is_draco(self) -> bool:
        return self.model_id in {"draco", "dracosho"}


# Draco tele raw astronomy FITS, measured on firmware 1.1.0.134: NAXIS1/2
# 4096 x 3072, XPIXSZ 2.394 um, BAYERPAT BGGR, RAWBITS 12.
DRACO_FITS_WIDTH = 4096
DRACO_FITS_HEIGHT = 3072
DRACO_PIXEL_SIZE_UM = 2.394


_DWARF3 = DeviceProfile(
    model_id="dwarf3",
    display_name="DWARF 3",
    focal_length_mm=150.0,
    aperture_mm=35.0,
    ws_client_id="0000DAF3-0000-1000-8000-00805F9B34FB",
    has_filterwheel=True,
    camera=CameraProfile(
        name="Sony IMX678 STARVIS 2",
        # Astronomy FITS files use the full raw array. This is intentionally
        # larger than the 3840x2160 consumer photo crop and must not be replaced
        # by the 1920x1080 preview-stream dimensions.
        resolution_x=3856,
        resolution_y=2180,
        bits_per_pixel=16,
        ad_converter_bits=12,
        max_binning=1,
        pixel_size_um=2.0,
        min_gain_db=40.0,
        max_gain_db=240.0,
        min_exposure_s=0.0001,
        max_exposure_s=120.0,
        electrons_per_adu=(2.75,),
        full_well_capacity_e=(11270.0,),
        raw_format="SRGGB12",
        bayer_pattern="RGGB",
    ),
    protocol=ProtocolProfile(
        family="v3",
        ws_major_version=1,
        ws_minor_version=20,
        ws_device_id=4,
        camera_commands="v3",
        focus_commands="v3",
        supports_runtime_discovery=True,
    ),
    capture=CaptureCapabilities(
        default_workflow="astro",
        supports_astro_workflow=True,
        supports_direct_photo=True,
        supports_fits=True,
        supports_binning=False,
        supports_frame_count=True,
        supports_progress_notifications=True,
        supports_observation_notifications=True,
        supports_stop=False,
        supports_abort=True,
        # DWARF 3 can emit a 60-second preparation countdown before exposing.
        preparation_allowance_s=60.0,
        configure_alpaca_exposure_in_background=True,
        reapply_during_transfer=True,
    ),
    filters=FilterCapabilities(
        # Names as in the DWARFLAB app, which renamed the third filter from
        # "Duo-Band" to "HO" (2026-11); DRACO is expected to add "SO".
        labels=("VIS", "Astro", "HO"),
        firmware_indices=(0, 1, 2),
        control_path="v3-camera-param",
        runtime_discovery=False,
    ),
)

_DWARFMINI = DeviceProfile(
    model_id="dwarfmini",
    display_name="DWARF mini",
    focal_length_mm=150.0,
    aperture_mm=30.0,
    ws_client_id="0000DAF4-0000-1000-8000-00805F9B34FB",
    has_filterwheel=True,
    camera=CameraProfile(
        name="Sony IMX662",
        # IMX662 active pixels are commonly reported as 1920x1080.
        resolution_x=1920,
        resolution_y=1080,
        bits_per_pixel=16,
        ad_converter_bits=12,
        max_binning=1,
        pixel_size_um=2.9,
        min_gain_db=40.0,
        max_gain_db=240.0,
        min_exposure_s=1.0,
        max_exposure_s=180.0,
        electrons_per_adu=(2.75,),
        full_well_capacity_e=(11270.0,),
        raw_format="SRGGB12",
        bayer_pattern="RGGB",
    ),
    protocol=ProtocolProfile(
        family="v3",
        ws_major_version=1,
        ws_minor_version=20,
        ws_device_id=4,
        camera_commands="v3",
        focus_commands="v3",
        supports_runtime_discovery=True,
    ),
    capture=CaptureCapabilities(
        default_workflow="astro",
        supports_astro_workflow=True,
        supports_direct_photo=True,
        supports_fits=True,
        supports_binning=True,
        supports_frame_count=True,
        supports_progress_notifications=True,
        supports_observation_notifications=True,
        supports_stop=False,
        supports_abort=True,
    ),
    filters=FilterCapabilities(
        labels=("Astro", "HO", "Dark"),
        firmware_indices=(1, 2, 3),
        control_path="astro-start-ir-index",
        runtime_discovery=False,
    ),
)

_DWARF2 = DeviceProfile(
    model_id="dwarf2",
    display_name="DWARF 2",
    focal_length_mm=100.0,
    aperture_mm=24.0,
    ws_client_id="0000DAF2-0000-1000-8000-00805F9B34FB",
    has_filterwheel=False,
    camera=CameraProfile(
        name="Sony IMX415",
        resolution_x=3840,
        resolution_y=2160,
        bits_per_pixel=16,
        ad_converter_bits=12,
        max_binning=2,
        pixel_size_um=1.45,
        min_gain_db=40.0,
        max_gain_db=240.0,
        min_exposure_s=0.00001,
        max_exposure_s=15.0,
        electrons_per_adu=(2.75,),
        full_well_capacity_e=(11270.0,),
        raw_format="SRGGB12",
        bayer_pattern="RGGB",
    ),
    protocol=ProtocolProfile(
        family="v3",
        ws_major_version=1,
        ws_minor_version=20,
        ws_device_id=4,
        camera_commands="v3",
        focus_commands="v3",
        supports_runtime_discovery=True,
    ),
    capture=CaptureCapabilities(
        default_workflow="astro",
        supports_astro_workflow=True,
        supports_direct_photo=True,
        supports_fits=True,
        supports_binning=True,
        supports_frame_count=True,
        supports_progress_notifications=True,
        supports_observation_notifications=True,
        supports_stop=False,
        supports_abort=True,
    ),
    filters=FilterCapabilities(
        labels=(),
        firmware_indices=(),
        control_path="none",
        runtime_discovery=False,
    ),
)

def _draco_profile(*, model_id: str, display_name: str, ws_client_id: str,
                   filters: FilterCapabilities) -> DeviceProfile:
    """Build a Draco edition profile.

    Both editions share optics, camera and protocol; they differ only in the
    filter wheel (APK 3.4.6 ``DeviceType`` hardware version 0 = Standard,
    1 = SHO, advertised over BLE as DAF6 and 000DAF07 respectively).
    """

    return DeviceProfile(
        model_id=model_id,
        display_name=display_name,
        # DWARFLAB specification: 90 mm aperture, 340 mm focal length.
        focal_length_mm=340.0,
        aperture_mm=90.0,
        ws_client_id=ws_client_id,
        has_filterwheel=True,
        camera=_DRACO_CAMERA,
        protocol=ProtocolProfile(
            family="v3",
            ws_major_version=1,
            ws_minor_version=20,
            ws_device_id=4,
            camera_commands="v3",
            focus_commands="v3",
            supports_runtime_discovery=True,
        ),
        capture=CaptureCapabilities(
            default_workflow="astro",
            supports_astro_workflow=True,
            supports_direct_photo=True,
            supports_fits=True,
            supports_binning=True,
            supports_frame_count=True,
            supports_progress_notifications=True,
            supports_observation_notifications=True,
            supports_stop=False,
            supports_abort=True,
            raw_folder_prefix="Draco_RAW_",
            retry_busy_mode_switch=True,
            restore_live_view=False,
        ),
        filters=filters,
        has_rotator=True,
        has_cooler=True,
        has_dew_heater=True,
    )


# Draco tele camera. Geometry is the raw astronomy FITS measured on Draco
# firmware 1.1.0.134; see docs/user-guide/device-models.md.
_DRACO_CAMERA = CameraProfile(
    name="Draco tele camera",
    resolution_x=DRACO_FITS_WIDTH,
    resolution_y=DRACO_FITS_HEIGHT,
    bits_per_pixel=16,
    ad_converter_bits=12,
    # Only 1x1 output has been verified on Draco hardware.
    max_binning=1,
    pixel_size_um=DRACO_PIXEL_SIZE_UM,
    min_gain_db=0.0,
    max_gain_db=240.0,
    # Draco firmware 1.1.0.153 astronomy exposure catalogue.
    min_exposure_s=0.0001,
    max_exposure_s=500.0,
    electrons_per_adu=(2.75,),
    full_well_capacity_e=(11270.0,),
    raw_format="SBGGR12",
    bayer_pattern="BGGR",
)

_DRACO = _draco_profile(
    model_id="draco",
    display_name="DWARF Draco",
    ws_client_id="0000DAF6-0000-1000-8000-00805F9B34FB",
    filters=FilterCapabilities(
        labels=("Astro", "HO", "Dark"),
        firmware_indices=(1, 2, 3),
        control_path="v3-camera-param",
        runtime_discovery=False,
    ),
)

_DRACO_SHO = _draco_profile(
    model_id="dracosho",
    display_name="DWARF Draco SHO",
    ws_client_id="000DAF07-0000-1000-8000-00805F9B34FB",
    filters=FilterCapabilities(
        # FilterType: ASTRO=1, HO=2, DARK=3, SO=4. SHO (5) is the firmware's combined
        # dual-filter capture, not a single physical filter, so it is not offered.
        labels=("Astro", "HO", "SO", "Dark"),
        firmware_indices=(1, 2, 4, 3),
        control_path="v3-camera-param",
        runtime_discovery=False,
    ),
)

_PROFILES: dict[str, DeviceProfile] = {
    "dwarf3": _DWARF3,
    "dwarfmini": _DWARFMINI,
    "dwarf2": _DWARF2,
    "draco": _DRACO,
    "dracosho": _DRACO_SHO,
}

_active_model_id = "dwarf3"


def configure_device_profile(settings: Settings) -> None:
    global _active_model_id
    _active_model_id = normalize_dwarf_device_model(settings.dwarf_device_model)


def get_active_device_profile() -> DeviceProfile:
    return _PROFILES.get(_active_model_id, _DWARF3)


def get_device_profile(model: str | None) -> DeviceProfile:
    model_id = normalize_dwarf_device_model(model)
    return _PROFILES.get(model_id, _DWARF3)


_BAYER_OFFSETS = {"RGGB": (0, 0), "GRBG": (1, 0), "GBRG": (0, 1), "BGGR": (1, 1)}


def bayer_offsets(profile: DeviceProfile) -> tuple[int, int]:
    """ASCOM BayerOffsetX/Y for the profile's colour filter array."""

    return _BAYER_OFFSETS.get(profile.camera.bayer_pattern.upper(), (0, 0))


def build_device_list(profile: DeviceProfile) -> list[dict[str, object]]:
    server_prefix = profile.display_name.replace(" ", "")
    devices: list[dict[str, object]] = [
        {
            "DeviceName": f"{profile.display_name} Telescope",
            "DeviceType": "Telescope",
            "DeviceNumber": 0,
            "UniqueID": f"{server_prefix}-Telescope",
        },
        {
            "DeviceName": f"{profile.display_name} Camera",
            "DeviceType": "Camera",
            "DeviceNumber": 0,
            "UniqueID": f"{server_prefix}-Camera",
        },
        {
            "DeviceName": f"{profile.display_name} Focuser",
            "DeviceType": "Focuser",
            "DeviceNumber": 0,
            "UniqueID": f"{server_prefix}-Focuser",
        },
    ]
    if profile.has_filterwheel:
        devices.append(
            {
                "DeviceName": f"{profile.display_name} Filter Wheel",
                "DeviceType": "FilterWheel",
                "DeviceNumber": 0,
                "UniqueID": f"{server_prefix}-FilterWheel",
            }
        )
    if profile.has_rotator:
        devices.append(
            {
                "DeviceName": f"{profile.display_name} Rotator",
                "DeviceType": "Rotator",
                "DeviceNumber": 0,
                "UniqueID": f"{server_prefix}-Rotator",
            }
        )
    if profile.has_dew_heater or profile.has_cooler:
        devices.append(
            {
                "DeviceName": f"{profile.display_name} Power",
                "DeviceType": "Switch",
                "DeviceNumber": 0,
                "UniqueID": f"{server_prefix}-Switch",
            }
        )
    return devices
