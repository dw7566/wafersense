"""Measurement reliability grading (WaferSense quality layer).

Extends :mod:`picqa.analysis.outlier`'s binary failed-contact flag into a
three-grade, auditable system:

* ``PASS``    — enters statistics
* ``SUSPECT`` — enters statistics, flagged for re-measurement review
* ``DEAD``    — excluded from statistics, reason recorded

Records are never deleted; every row keeps its grade and reason so the
filtering itself can be audited.
"""

from picqa.quality.deadrun import (
    DEAD,
    PASS,
    SUSPECT,
    apply_quality,
    grade_measurement,
    usable_only,
)

__all__ = [
    "PASS",
    "SUSPECT",
    "DEAD",
    "grade_measurement",
    "apply_quality",
    "usable_only",
]
