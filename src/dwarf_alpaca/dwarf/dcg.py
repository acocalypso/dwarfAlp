"""High dynamic range merge of Draco dual-conversion-gain (DCG) frames.

The Draco saves every raw frame as a main file plus the two sensor channels,
``*_HCG.fits`` (high conversion gain: low noise, clips early) and ``*_LCG.fits``
(low conversion gain: about 5.9x less signal, keeps the highlights). The main
file is a 12-bit blend that clips together with HCG (measured 2026-11-30, see
docs/user-guide/draco.md). This module combines HCG and LCG linearly:

* below ``blend_start`` the result is HCG,
* above ``blend_end`` it is ``black + (LCG - black) * ratio``,
* in between the two are cross-faded to avoid a visible seam.

The result keeps the black level and the HCG scale, so faint signal is
unchanged, while highlights extend up to about (4092 - 256) * 5.87 + 256
= ~22,800 ADU instead of clipping at 4092.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

# Measured on a Draco SHO, firmware 1.1.0.134, gain 0: HCG/LCG = 5.87
# (p10-p90 5.80-5.95 over 6.3 Mpx); black level 256; HCG clips at 4092.
DEFAULT_RATIO = 5.87
DEFAULT_BLACK_LEVEL = 256.0
HCG_CLIP_LEVEL = 4092.0

# Ratio estimation needs well-exposed pixels in both channels; deep-sky frames
# rarely have enough, so the default ratio is used then.
_MIN_RATIO_SAMPLES = 200_000
_RATIO_PLAUSIBLE = (3.0, 12.0)


@dataclass(frozen=True)
class DcgMergeResult:
    image: np.ndarray
    ratio: float
    ratio_source: str  # "estimated" or "default"
    ratio_samples: int
    hcg_saturated_fraction: float
    max_value: int


def estimate_ratio(
    hcg: np.ndarray,
    lcg: np.ndarray,
    *,
    black_level: float = DEFAULT_BLACK_LEVEL,
    clip_level: float = HCG_CLIP_LEVEL,
) -> tuple[float | None, int]:
    """Median HCG/LCG signal ratio over well-exposed, unsaturated pixels."""

    h = hcg.astype(np.float64, copy=False)
    low = lcg.astype(np.float64, copy=False)
    mask = (h > black_level + 200.0) & (h < clip_level * 0.85) & (low > black_level + 20.0)
    samples = int(mask.sum())
    if samples < _MIN_RATIO_SAMPLES:
        return None, samples
    ratio = float(np.median((h[mask] - black_level) / (low[mask] - black_level)))
    if not _RATIO_PLAUSIBLE[0] <= ratio <= _RATIO_PLAUSIBLE[1]:
        return None, samples
    return ratio, samples


def merge_dcg(
    hcg: np.ndarray,
    lcg: np.ndarray,
    *,
    ratio: float | None = None,
    black_level: float = DEFAULT_BLACK_LEVEL,
    clip_level: float = HCG_CLIP_LEVEL,
    blend_start_fraction: float = 0.80,
    blend_end_fraction: float = 0.95,
) -> DcgMergeResult:
    """Merge HCG and LCG channels into one linear uint16 frame.

    ``ratio`` None estimates it from the frame and falls back to
    :data:`DEFAULT_RATIO` when the frame has too few well-exposed pixels.
    """

    if hcg.shape != lcg.shape:
        raise ValueError(f"HCG {hcg.shape} and LCG {lcg.shape} shapes differ")
    samples = 0
    if ratio is None:
        estimated, samples = estimate_ratio(
            hcg, lcg, black_level=black_level, clip_level=clip_level
        )
        if estimated is not None:
            used_ratio, source = estimated, "estimated"
        else:
            used_ratio, source = DEFAULT_RATIO, "default"
    else:
        used_ratio, source = float(ratio), "configured"
    if used_ratio <= 0:
        raise ValueError("ratio must be positive")

    h = hcg.astype(np.float32)
    scaled_lcg = (lcg.astype(np.float32) - black_level) * used_ratio + black_level
    start = black_level + (clip_level - black_level) * blend_start_fraction
    end = black_level + (clip_level - black_level) * blend_end_fraction
    weight = np.clip((h - start) / max(end - start, 1.0), 0.0, 1.0)
    merged = h * (1.0 - weight) + scaled_lcg * weight
    image = np.clip(np.rint(merged), 0, 65535).astype(np.uint16)
    return DcgMergeResult(
        image=image,
        ratio=used_ratio,
        ratio_source=source,
        ratio_samples=samples,
        hcg_saturated_fraction=float((hcg >= clip_level).mean()),
        max_value=int(image.max()) if image.size else 0,
    )


def companion_paths(main_path: str) -> tuple[list[str], list[str]]:
    """Candidate ``_HCG`` / ``_LCG`` paths for a main frame path.

    The Draco renames a frame it could not stack to ``failed_<name>``; the
    companion files may or may not carry that prefix, so both are offered.
    """

    folder, _, name = main_path.rpartition("/")
    prefix = f"{folder}/" if folder else ""
    stem = name[:-5] if name.lower().endswith(".fits") else name.rsplit(".", 1)[0]
    stems = [stem]
    if stem.startswith("failed_"):
        stems.append(stem[len("failed_") :])
    else:
        stems.append(f"failed_{stem}")
    hcg = [f"{prefix}{s}_HCG.fits" for s in stems]
    lcg = [f"{prefix}{s}_LCG.fits" for s in stems]
    return hcg, lcg
