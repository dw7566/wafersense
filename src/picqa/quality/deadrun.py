"""Dead-run detection for raw measurements and extracted feature rows.

Two rule layers, combined worst-grade-wins:

1. **Raw layer** (:func:`grade_measurement`) — operates on a
   :class:`picqa.io.schemas.Measurement` before feature extraction:
   empty/NaN sweeps, flat optical response, non-physical insertion loss,
   missing or all-zero IV.

2. **Feature layer** (inside :func:`apply_quality`) — operates on the
   extracted feature DataFrame and reuses the thresholds of
   :func:`picqa.analysis.outlier.flag_failed_contacts`: a die whose tuning
   slope and leakage both sit at the noise floor never made electrical
   contact, so its electrical/EO features are DEAD; incomplete feature
   extraction (NaN FSR or notch) downgrades to SUSPECT.

The result is added to the feature table as two columns, ``Quality`` and
``QualityReason``; nothing is dropped.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from picqa.io.schemas import Measurement

PASS = "PASS"
SUSPECT = "SUSPECT"
DEAD = "DEAD"

_ORDER = {PASS: 0, SUSPECT: 1, DEAD: 2}

# ---- raw-layer thresholds (tunable) ---------------------------------------
IL_FLAT_RANGE_DB = 1.0     # optical dynamic range below this => no fringes
IL_MAX_PHYS_DB = 5.0       # passive transmission above +5 dB is non-physical
IL_MIN_PHYS_DB = -90.0     # below instrument noise floor
MIN_SWEEP_POINTS = 50

# ---- feature-layer thresholds (match picqa.analysis.outlier defaults) -----
SLOPE_THRESHOLD_PM_PER_V = 30.0
LEAKAGE_THRESHOLD_PA = 1_000.0


def combine(*grades: tuple[str, str]) -> tuple[str, str]:
    """Worst grade wins; keeps the reason attached to that grade."""
    return max(grades, key=lambda g: _ORDER[g[0]])


def grade_measurement(m: Measurement) -> tuple[str, str]:
    """Raw-layer grade for one parsed measurement."""
    if not m.sweeps:
        return DEAD, "NO_SWEEPS"

    worst: tuple[str, str] = (PASS, "")
    for sweep in m.sweeps:
        wl, il = sweep.wavelength_nm, sweep.insertion_loss_db
        if wl.size < MIN_SWEEP_POINTS:
            worst = combine(worst, (DEAD, f"TOO_FEW_POINTS({wl.size})"))
            continue
        if not (np.all(np.isfinite(wl)) and np.all(np.isfinite(il))):
            worst = combine(worst, (DEAD, "NAN_OR_INF"))
            continue
        rng = float(np.max(il) - np.min(il))
        if float(np.max(il)) > IL_MAX_PHYS_DB:
            worst = combine(worst, (DEAD, f"IL_ABOVE_PHYSICAL({np.max(il):.1f}dB)"))
        elif float(np.min(il)) < IL_MIN_PHYS_DB:
            worst = combine(worst, (DEAD, f"IL_BELOW_NOISE({np.min(il):.1f}dB)"))
        elif rng < IL_FLAT_RANGE_DB:
            worst = combine(worst, (DEAD, f"FLAT_RESPONSE({rng:.2f}dB)"))

    if m.iv is None:
        worst = combine(worst, (SUSPECT, "NO_IV"))
    elif np.all(m.iv.current == 0.0):
        worst = combine(worst, (DEAD, "IV_ALL_ZERO"))

    return worst


def _key_cols(df: pd.DataFrame) -> list[str]:
    return [c for c in ("Wafer", "Session", "Die", "TestSite", "Device")
            if c in df.columns]


def apply_quality(
    measurements: list[Measurement],
    features: pd.DataFrame,
    *,
    slope_threshold_pm_per_v: float = SLOPE_THRESHOLD_PM_PER_V,
    leakage_threshold_pa: float = LEAKAGE_THRESHOLD_PA,
) -> pd.DataFrame:
    """Return ``features`` with ``Quality`` and ``QualityReason`` columns.

    Raw-layer grades are joined onto the feature table by
    (Wafer, Session, Die, TestSite, Device), then feature-layer rules are
    applied and the worst grade wins.
    """
    raw_rows = []
    for m in measurements:
        grade, reason = grade_measurement(m)
        raw_rows.append({
            "Wafer": m.wafer, "Session": m.session,
            "Die": f"({m.die_col},{m.die_row})",
            "TestSite": m.test_site, "Device": m.device_name,
            "_raw_q": grade, "_raw_r": reason,
        })
    raw = pd.DataFrame(raw_rows)

    out = features.copy()
    keys = _key_cols(out)
    if keys and not raw.empty:
        out = out.merge(raw[keys + ["_raw_q", "_raw_r"]], on=keys, how="left")
    else:  # pragma: no cover - defensive
        out["_raw_q"], out["_raw_r"] = PASS, ""
    out["_raw_q"] = out["_raw_q"].fillna(PASS)
    out["_raw_r"] = out["_raw_r"].fillna("")

    # feature layer -----------------------------------------------------
    slope = out.get("dLambda_dV_pm_per_V", pd.Series(np.nan, index=out.index))
    leak = out.get("I_at_-1V_pA", pd.Series(np.nan, index=out.index))
    contact_dead = (slope.abs().fillna(0) < slope_threshold_pm_per_v) & \
                   (leak.abs().fillna(0) < leakage_threshold_pa)
    extraction_nan = pd.Series(False, index=out.index)
    for col in ("FSR_nm", "Notch_at_0V_nm"):
        if col in out.columns:
            extraction_nan |= ~np.isfinite(out[col].astype(float))

    qualities, reasons = [], []
    for i in out.index:
        g: tuple[str, str] = (str(out.at[i, "_raw_q"]), str(out.at[i, "_raw_r"]))
        if bool(contact_dead.at[i]):
            g = combine(g, (DEAD, "FAILED_CONTACT"))
        if bool(extraction_nan.at[i]):
            g = combine(g, (SUSPECT, "FEATURE_EXTRACTION_INCOMPLETE"))
        qualities.append(g[0])
        reasons.append(g[1])

    out["Quality"] = qualities
    out["QualityReason"] = reasons
    return out.drop(columns=["_raw_q", "_raw_r"])


def usable_only(features: pd.DataFrame) -> pd.DataFrame:
    """Rows that may enter statistics (PASS + SUSPECT; DEAD excluded)."""
    if "Quality" not in features.columns:
        raise KeyError("run apply_quality() first — 'Quality' column missing")
    return features[features["Quality"] != DEAD].copy()
