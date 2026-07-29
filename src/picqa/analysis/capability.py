"""Process-capability indices for wafer-level metrics (WaferSense layer).

Complements :mod:`picqa.analysis.wafer_uniformity` (which asks *where* on the
wafer variation comes from) with the question *is the spread acceptable
against spec*:

* **NU**  = (max - min) / (2 * mean) * 100  [%]
* **CV**  = std / \\|mean\\| * 100  [%]
* **Cpk** = min(USL - mean, mean - LSL) / (3 * std) — one-sided specs
  supported by leaving the other bound ``None``

Industry reading of Cpk: >= 1.33 stable, 1.00-1.33 marginal, < 1.00
incapable — spec violations are statistically expected even if none have
been observed yet.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Spec:
    """Spec limits for one metric; either bound may be ``None`` (one-sided)."""
    lsl: float | None = None
    usl: float | None = None
    unit: str = ""
    label: str = ""


# Demo spec book calibrated to the HY202103 dataset. In production these
# values come from the product spec sheet — replace before real use.
SPEC_BOOK: dict[str, Spec] = {
    "PeakIL_dB": Spec(lsl=-13.0, usl=None, unit="dB", label="Peak IL"),
    "TuningSlope_pm_per_V": Spec(lsl=100.0, usl=None, unit="pm/V",
                                 label="Tuning Slope |d\u03bb/dV|"),
    "Vpi_V": Spec(lsl=None, usl=40.0, unit="V", label="V\u03c0"),
    "FSR_nm": Spec(lsl=None, usl=None, unit="nm", label="FSR"),  # monitor only
}

DEFAULT_METRICS = ["PeakIL_dB", "TuningSlope_pm_per_V", "Vpi_V"]


def add_derived_metrics(features: pd.DataFrame) -> pd.DataFrame:
    """Add ``Vpi_V`` derived from FSR and tuning slope.

    A pi phase shift moves the interference pattern by half an FSR, so
    ``Vpi = (FSR/2) / |dLambda/dV|``. With FSR in nm and the slope in pm/V:
    ``Vpi_V = FSR_nm * 500 / |dLambda_dV_pm_per_V|``.
    """
    out = features.copy()
    if "dLambda_dV_pm_per_V" in out.columns:
        out["TuningSlope_pm_per_V"] = out["dLambda_dV_pm_per_V"].abs()
    else:
        out["TuningSlope_pm_per_V"] = np.nan
    if {"FSR_nm", "TuningSlope_pm_per_V"}.issubset(out.columns):
        slope = out["TuningSlope_pm_per_V"].replace(0, np.nan)
        out["Vpi_V"] = out["FSR_nm"].astype(float) * 500.0 / slope
    else:
        out["Vpi_V"] = np.nan
    return out


def nu_percent(values: np.ndarray) -> float:
    v = values[np.isfinite(values)]
    if v.size == 0 or float(np.mean(v)) == 0.0:
        return float("nan")
    return (float(np.max(v)) - float(np.min(v))) / (2.0 * abs(float(np.mean(v)))) * 100.0


def cv_percent(values: np.ndarray) -> float:
    v = values[np.isfinite(values)]
    if v.size < 2 or float(np.mean(v)) == 0.0:
        return float("nan")
    return float(np.std(v, ddof=1)) / abs(float(np.mean(v))) * 100.0


def cpk(values: np.ndarray, spec: Spec) -> float:
    v = values[np.isfinite(values)]
    if v.size < 2:
        return float("nan")
    m, s = float(np.mean(v)), float(np.std(v, ddof=1))
    if s == 0.0:
        return float("inf")
    candidates = []
    if spec.usl is not None:
        candidates.append((spec.usl - m) / (3.0 * s))
    if spec.lsl is not None:
        candidates.append((m - spec.lsl) / (3.0 * s))
    return min(candidates) if candidates else float("nan")


def cpk_grade(value: float) -> str:
    if not np.isfinite(value):
        return "n/a"
    if value >= 1.33:
        return "stable"
    if value >= 1.0:
        return "marginal"
    return "incapable"


def capability_summary(
    features: pd.DataFrame,
    *,
    metrics: list[str] | None = None,
    group_by: list[str] | None = None,
    spec_book: dict[str, Spec] | None = None,
) -> pd.DataFrame:
    """One row per (group, metric) with n/mean/std/NU/CV/Cpk/Grade.

    ``features`` should already be quality-filtered
    (:func:`picqa.quality.usable_only`) and carry derived metrics
    (:func:`add_derived_metrics`).
    """
    metrics = metrics or DEFAULT_METRICS
    group_by = group_by or ["Wafer", "Band"]
    spec_book = spec_book or SPEC_BOOK
    group_by = [c for c in group_by if c in features.columns]

    rows: list[dict] = []
    grouped = features.groupby(group_by) if group_by else [((), features)]
    for key, df in grouped:
        key = key if isinstance(key, tuple) else (key,)
        for metric in metrics:
            if metric not in df.columns:
                continue
            values = df[metric].astype(float).to_numpy()
            spec = spec_book.get(metric, Spec())
            c = cpk(values, spec)
            finite = values[np.isfinite(values)]
            rows.append({
                **dict(zip(group_by, key)),
                "Metric": metric,
                "Label": spec.label or metric,
                "Unit": spec.unit,
                "n": int(finite.size),
                "Mean": float(np.mean(finite)) if finite.size else np.nan,
                "Std": float(np.std(finite, ddof=1)) if finite.size > 1 else np.nan,
                "NU_pct": nu_percent(values),
                "CV_pct": cv_percent(values),
                "Cpk": c,
                "Grade": cpk_grade(c),
            })
    return pd.DataFrame(rows)
