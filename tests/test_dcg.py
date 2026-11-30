"""Draco dual-conversion-gain HDR merge."""

import asyncio

import numpy as np
import pytest
from fastapi.testclient import TestClient

from dwarf_alpaca.config.settings import Settings
from dwarf_alpaca.dwarf import dcg
from dwarf_alpaca.dwarf.session import DwarfSession
from dwarf_alpaca.server import build_app

BLACK = 256.0
RATIO = 5.87


def _channels(signal: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Noise-free HCG/LCG pair for a linear signal (ADU above black, HCG scale)."""

    hcg = np.clip(signal + BLACK, 0, dcg.HCG_CLIP_LEVEL).astype(np.uint16)
    lcg = np.clip(signal / RATIO + BLACK, 0, dcg.HCG_CLIP_LEVEL).astype(np.uint16)
    return hcg, lcg


def _fits(image: np.ndarray) -> bytes:
    cards = [
        "SIMPLE  =                    T",
        "BITPIX  =                   16",
        "NAXIS   =                    2",
        f"NAXIS1  = {image.shape[1]:>20}",
        f"NAXIS2  = {image.shape[0]:>20}",
        "BZERO   =                32768",
        "BSCALE  =                    1",
        "END",
    ]
    header = "".join(card.ljust(80) for card in cards).encode("ascii")
    header += b" " * (-len(header) % 2880)
    data = (image.astype(np.int32) - 32768).astype(">i2").tobytes()
    return header + data + b"\0" * (-len(data) % 2880)


def test_merge_keeps_faint_signal_and_recovers_clipped_highlights():
    signal = np.linspace(0, 20000, 600 * 1000, dtype=np.float64).reshape(600, 1000)
    hcg, lcg = _channels(signal)
    result = dcg.merge_dcg(hcg, lcg, ratio=RATIO)
    image = result.image.astype(np.float64)
    faint = signal < 2500
    assert np.array_equal(result.image[faint], hcg[faint])
    bright = signal > 6000  # far beyond the HCG clip
    expected = signal[bright] + BLACK
    assert np.max(np.abs(image[bright] - expected) / expected) < 0.01
    assert result.max_value > 19000
    assert result.ratio_source == "configured"


def test_merge_is_continuous_across_the_blend_zone():
    signal = np.linspace(2500, 4000, 200_000, dtype=np.float64).reshape(200, 1000)
    hcg, lcg = _channels(signal)
    image = dcg.merge_dcg(hcg, lcg, ratio=RATIO).image.astype(np.float64)
    steps = np.diff(image.ravel())
    assert steps.min() > -RATIO - 1  # only LCG quantisation, no seam jump
    assert steps.max() < RATIO + 1


def test_ratio_estimated_from_well_exposed_frame():
    rng = np.random.default_rng(1)
    signal = rng.uniform(300, 3000, size=(700, 700))
    hcg, lcg = _channels(signal)
    ratio, samples = dcg.estimate_ratio(hcg, lcg)
    assert samples > 200_000
    assert ratio == pytest.approx(RATIO, rel=0.02)
    assert dcg.merge_dcg(hcg, lcg).ratio_source == "estimated"


def test_dark_frame_falls_back_to_default_ratio():
    hcg = np.full((500, 500), 260, dtype=np.uint16)
    lcg = np.full((500, 500), 257, dtype=np.uint16)
    result = dcg.merge_dcg(hcg, lcg)
    assert result.ratio_source == "default"
    assert result.ratio == dcg.DEFAULT_RATIO
    assert np.array_equal(result.image, hcg)


def test_shape_mismatch_rejected():
    with pytest.raises(ValueError):
        dcg.merge_dcg(np.zeros((2, 2), np.uint16), np.zeros((2, 3), np.uint16))


def test_companion_paths_cover_failed_prefix():
    hcg, lcg = dcg.companion_paths("/Astronomy/F/failed_1s0_Astro_20261130-062338726_7C.fits")
    assert hcg == [
        "/Astronomy/F/failed_1s0_Astro_20261130-062338726_7C_HCG.fits",
        "/Astronomy/F/1s0_Astro_20261130-062338726_7C_HCG.fits",
    ]
    assert lcg[0].endswith("failed_1s0_Astro_20261130-062338726_7C_LCG.fits")
    hcg, _ = dcg.companion_paths("/A/0.2s0_SO_x_8C.fits")
    assert hcg == ["/A/0.2s0_SO_x_8C_HCG.fits", "/A/failed_0.2s0_SO_x_8C_HCG.fits"]


class _FakeFtp:
    def __init__(self, files: dict[str, bytes]):
        self.files = files
        self.requests: list[str] = []

    async def download(self, path: str) -> bytes:
        self.requests.append(path)
        if path not in self.files:
            raise FileNotFoundError(path)
        return self.files[path]


def _session(**settings) -> DwarfSession:
    return DwarfSession(Settings(force_simulation=True, dwarf_device_model="dracosho", **settings))


def test_session_merges_only_when_enabled():
    signal = np.linspace(0, 15000, 300 * 400).reshape(300, 400)
    hcg, lcg = _channels(signal)
    main = hcg.copy()
    path = "/Astronomy/Draco_RAW_TELE_x/1s0_Astro_20261130-062328114_8C.fits"
    files = {path[:-5] + "_HCG.fits": _fits(hcg), path[:-5] + "_LCG.fits": _fits(lcg)}

    off = _session()
    off._ftp_client = _FakeFtp(files)
    assert asyncio.run(off._maybe_merge_draco_dcg(path, main)) is main
    assert off._ftp_client.requests == []

    on = _session(draco_hdr_merge=True)
    on._ftp_client = _FakeFtp(files)
    merged = asyncio.run(on._maybe_merge_draco_dcg(path, main))
    assert merged.max() > 14000 > main.max()
    assert on.camera_state.hdr_merged is True


def test_session_keeps_main_frame_when_a_channel_is_missing():
    path = "/Astronomy/Draco_RAW_TELE_x/1s0_Astro_x_8C.fits"
    session = _session(draco_hdr_merge=True)
    session._ftp_client = _FakeFtp({path[:-5] + "_HCG.fits": _fits(np.zeros((4, 4), np.uint16))})
    main = np.full((4, 4), 4092, np.uint16)
    assert asyncio.run(session._maybe_merge_draco_dcg(path, main)) is main
    assert session.camera_state.hdr_merged is False


def test_session_never_merges_on_non_draco_models():
    session = DwarfSession(
        Settings(force_simulation=True, dwarf_device_model="dwarf3", draco_hdr_merge=True)
    )
    assert session.draco_hdr_merge_enabled() is False


def test_maxadu_reflects_hdr_merge():
    for enabled, expected in ((False, 4095), (True, 65535)):
        client = TestClient(
            build_app(
                Settings(
                    force_simulation=True,
                    dwarf_device_model="dracosho",
                    draco_hdr_merge=enabled,
                )
            )
        )
        assert client.get("/api/v1/camera/0/maxadu").json()["Value"] == expected
