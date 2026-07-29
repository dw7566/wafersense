"""Tests for the WaferSense layer: quality grading and capability indices."""

from __future__ import annotations

import numpy as np
import pandas as pd

from picqa.analysis.capability import (
    Spec,
    add_derived_metrics,
    capability_summary,
    cpk,
    cpk_grade,
    cv_percent,
    nu_percent,
)
from picqa.io.schemas import IVMeasurement, Measurement, WavelengthSweep
from picqa.quality import DEAD, PASS, SUSPECT, apply_quality, grade_measurement, usable_only


# --------------------------- helpers ------------------------------------ #
def _sweep(il: np.ndarray, wl: np.ndarray | None = None) -> WavelengthSweep:
    wl = wl if wl is not None else np.linspace(1540.0, 1560.0, il.size)
    return WavelengthSweep(wavelength_nm=wl, insertion_loss_db=il, dc_bias_v=0.0)


def _meas(sweeps, iv=None, **kw) -> Measurement:
    defaults = dict(wafer="D99", die_col=0, die_row=0, test_site="DCM_LMZO",
                    device_name="MZM_TEST", session="s1")
    defaults.update(kw)
    return Measurement(sweeps=sweeps, iv=iv, **defaults)


def _healthy_il(n: int = 400) -> np.ndarray:
    wl = np.linspace(1540.0, 1560.0, n)
    return -8.0 - 6.0 * np.cos(2 * np.pi * (wl - 1540.0) / 4.0) ** 2


# ------------------------ grade_measurement ----------------------------- #
def test_no_sweeps_is_dead():
    grade, reason = grade_measurement(_meas([]))
    assert grade == DEAD and reason == "NO_SWEEPS"


def test_nan_sweep_is_dead():
    grade, reason = grade_measurement(_meas([_sweep(np.full(200, np.nan))]))
    assert grade == DEAD and reason == "NAN_OR_INF"


def test_flat_response_is_dead():
    grade, reason = grade_measurement(_meas([_sweep(np.full(200, -8.0))]))
    assert grade == DEAD and reason.startswith("FLAT_RESPONSE")


def test_nonphysical_gain_is_dead():
    grade, reason = grade_measurement(_meas([_sweep(np.linspace(-10.0, 12.0, 200))]))
    assert grade == DEAD and reason.startswith("IL_ABOVE_PHYSICAL")


def test_all_zero_iv_is_dead():
    iv = IVMeasurement(voltage=np.linspace(-2, 1, 10), current=np.zeros(10))
    grade, reason = grade_measurement(_meas([_sweep(_healthy_il())], iv=iv))
    assert grade == DEAD and reason == "IV_ALL_ZERO"


def test_missing_iv_is_suspect_not_dead():
    grade, reason = grade_measurement(_meas([_sweep(_healthy_il())], iv=None))
    assert grade == SUSPECT and reason == "NO_IV"


def test_healthy_measurement_passes():
    iv = IVMeasurement(voltage=np.linspace(-2, 1, 10),
                       current=np.linspace(1e-10, 1e-6, 10))
    grade, _ = grade_measurement(_meas([_sweep(_healthy_il())], iv=iv))
    assert grade == PASS


# --------------------------- apply_quality ------------------------------ #
def _features_df() -> pd.DataFrame:
    return pd.DataFrame([
        # good die: strong slope, real leakage
        dict(Wafer="D99", Session="s1", Die="(0,0)", TestSite="DCM_LMZO",
             Device="MZM_TEST", FSR_nm=5.0, Notch_at_0V_nm=1550.0,
             dLambda_dV_pm_per_V=-200.0, **{"I_at_-1V_pA": 5000.0}),
        # failed contact: slope AND leakage both at noise floor
        dict(Wafer="D99", Session="s1", Die="(1,0)", TestSite="DCM_LMZO",
             Device="MZM_TEST", FSR_nm=5.0, Notch_at_0V_nm=1550.0,
             dLambda_dV_pm_per_V=-5.0, **{"I_at_-1V_pA": 100.0}),
        # optically fine but FSR extraction failed -> SUSPECT
        dict(Wafer="D99", Session="s1", Die="(2,0)", TestSite="DCM_LMZO",
             Device="MZM_TEST", FSR_nm=np.nan, Notch_at_0V_nm=1550.0,
             dLambda_dV_pm_per_V=-150.0, **{"I_at_-1V_pA": 3000.0}),
    ])


def _measurements_for_df() -> list[Measurement]:
    iv = IVMeasurement(voltage=np.linspace(-2, 1, 10),
                       current=np.linspace(1e-10, 1e-6, 10))
    return [_meas([_sweep(_healthy_il())], iv=iv, die_col=c, die_row=0)
            for c in (0, 1, 2)]


def test_apply_quality_grades_and_reasons():
    out = apply_quality(_measurements_for_df(), _features_df())
    by_die = out.set_index("Die")
    assert by_die.loc["(0,0)", "Quality"] == PASS
    assert by_die.loc["(1,0)", "Quality"] == DEAD
    assert by_die.loc["(1,0)", "QualityReason"] == "FAILED_CONTACT"
    assert by_die.loc["(2,0)", "Quality"] == SUSPECT


def test_modulating_device_with_low_leakage_is_not_failed_contact():
    """AND-rule refinement over outlier.py's OR: optical response proves contact."""
    df = _features_df().iloc[[0]].copy()
    df["I_at_-1V_pA"] = 10.0        # below leakage threshold
    df["dLambda_dV_pm_per_V"] = -200.0  # but clearly modulating
    out = apply_quality(_measurements_for_df()[:1], df)
    assert out["Quality"].iloc[0] == PASS


def test_usable_only_drops_dead_keeps_suspect():
    out = apply_quality(_measurements_for_df(), _features_df())
    usable = usable_only(out)
    assert len(usable) == 2 and DEAD not in set(usable["Quality"])


# ---------------------------- capability -------------------------------- #
def test_nu_cv_basic():
    v = np.array([9.0, 10.0, 11.0])
    assert abs(nu_percent(v) - 10.0) < 1e-9
    assert abs(cv_percent(v) - 10.0) < 1e-6


def test_cpk_one_sided_and_grade():
    v = np.array([10.0, 10.5, 9.5, 10.2, 9.8])
    assert cpk(v, Spec(usl=14.0)) > 1.33
    assert cpk_grade(cpk(v, Spec(usl=14.0))) == "stable"
    assert cpk_grade(cpk(v, Spec(usl=10.6))) == "incapable"


def test_add_derived_metrics_vpi_formula():
    df = pd.DataFrame({"FSR_nm": [5.0], "dLambda_dV_pm_per_V": [-100.0]})
    out = add_derived_metrics(df)
    # Vpi = FSR_nm * 500 / |slope| = 5 * 500 / 100 = 25 V
    assert abs(out["Vpi_V"].iloc[0] - 25.0) < 1e-9
    assert abs(out["TuningSlope_pm_per_V"].iloc[0] - 100.0) < 1e-9


def test_capability_summary_groups_and_grades():
    df = add_derived_metrics(pd.DataFrame({
        "Wafer": ["W1"] * 4, "Band": ["O"] * 4,
        "FSR_nm": [5.0, 5.1, 4.9, 5.0],
        "dLambda_dV_pm_per_V": [-200.0, -210.0, -195.0, -205.0],
        "PeakIL_dB": [-8.0, -8.2, -7.9, -8.1],
    }))
    summary = capability_summary(df)
    assert set(summary["Grade"]).issubset({"stable", "marginal", "incapable", "n/a"})
    assert (summary["n"] == 4).all()


# ------------------------- 다중 LLM 제공자 판별 -------------------------- #
def test_detect_provider_by_key_prefix():
    from picqa.report.llm_client import detect_provider
    assert detect_provider("sk-ant-abc").key == "anthropic"
    assert detect_provider("AIzaSyABC").key == "gemini"
    assert detect_provider("sk-or-v1-abc").key == "openrouter"
    assert detect_provider("sk-proj-abc").key == "openai"
    assert detect_provider("sk-abc").key == "openai"


def test_unknown_key_falls_back_to_openai_compatible():
    from picqa.report.llm_client import detect_provider
    assert detect_provider("hf_something").key == "compatible"
    assert detect_provider("").key == "compatible"


def test_no_key_returns_rule_based(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    from picqa.report.insight import generate_insight
    features = pd.DataFrame({"Quality": ["PASS"], "QualityReason": [""]})
    cap = pd.DataFrame([{"Wafer": "W", "Band": "O", "Label": "V\u03c0", "Cpk": 0.5,
                         "Grade": "incapable", "n": 3, "Mean": 1.0, "Std": 1.0,
                         "NU_pct": 1.0, "CV_pct": 1.0, "Metric": "Vpi_V", "Unit": "V"}])
    text, status = generate_insight(features, cap, api_key="")
    assert status == "rule" and "[데이터 신뢰성]" in text


def test_llm_failure_surfaces_reason_and_keeps_report(monkeypatch):
    """실패해도 리포트는 나오고, 사유가 상태에 남는다 (조용한 폴백 금지)."""
    import picqa.report.insight as insight_mod
    monkeypatch.setattr(insight_mod, "call_llm",
                        lambda *a, **k: (None, "llm-failed: HTTP 401 (테스트)"))
    features = pd.DataFrame({"Quality": ["PASS"], "QualityReason": [""]})
    cap = pd.DataFrame([{"Wafer": "W", "Band": "O", "Label": "V\u03c0", "Cpk": 0.5,
                         "Grade": "incapable", "n": 3, "Mean": 1.0, "Std": 1.0,
                         "NU_pct": 1.0, "CV_pct": 1.0, "Metric": "Vpi_V", "Unit": "V"}])
    text, status = insight_mod.generate_insight(features, cap, api_key="sk-ant-bad")
    assert status.startswith("llm-failed:") and "[데이터 신뢰성]" in text


def test_llm_success_status_names_provider(monkeypatch):
    import picqa.report.insight as insight_mod
    monkeypatch.setattr(insight_mod, "call_llm",
                        lambda *a, **k: ("AI 리포트 본문", "llm:Google (Gemini)/gemini-2.5-flash"))
    features = pd.DataFrame({"Quality": ["PASS"], "QualityReason": [""]})
    cap = pd.DataFrame([{"Wafer": "W", "Band": "O", "Label": "V\u03c0", "Cpk": 2.0,
                         "Grade": "stable", "n": 3, "Mean": 1.0, "Std": 1.0,
                         "NU_pct": 1.0, "CV_pct": 1.0, "Metric": "Vpi_V", "Unit": "V"}])
    text, status = insight_mod.generate_insight(features, cap, api_key="AIzaTest")
    assert text == "AI 리포트 본문" and status.startswith("llm:Google")


def test_gemini_model_fallback_on_404(monkeypatch):
    """404(모델 사용 중단)는 다음 후보로 자동 재시도한다."""
    import urllib.error
    from picqa.report import llm_client as lc

    calls = []

    class FakeResp:
        def __init__(self, body):
            self._body = body
        def read(self):
            return self._body
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout=None):
        calls.append(req.full_url if hasattr(req, "full_url") else req.get_full_url())
        if len(calls) == 1:
            raise urllib.error.HTTPError(req.full_url, 404, "not found", {},
                                         __import__("io").BytesIO(b'{"error":{"message":"no longer available"}}'))
        import json
        return FakeResp(json.dumps({
            "candidates": [{"content": {"parts": [{"text": "합성 테스트 리포트"}]}}]
        }).encode())

    monkeypatch.setattr(lc.urllib.request, "urlopen", fake_urlopen)
    text, status = lc.call_llm("prompt", "AQ.AbTestKey", provider_key="gemini")
    assert text == "합성 테스트 리포트"
    assert status == "llm:Google (Gemini)/gemini-3.5-flash"
    assert len(calls) == 2  # 첫 후보 실패 -> 두 번째 후보 성공


def test_auth_failure_does_not_loop_through_models(monkeypatch):
    """401/403은 모델을 바꿔봐야 소용없으므로 즉시 중단한다."""
    import urllib.error
    from picqa.report import llm_client as lc

    calls = []

    def fake_urlopen(req, timeout=None):
        calls.append(1)
        raise urllib.error.HTTPError(req.full_url, 401, "unauthorized", {},
                                     __import__("io").BytesIO(b'{"error":{"message":"bad key"}}'))

    monkeypatch.setattr(lc.urllib.request, "urlopen", fake_urlopen)
    text, status = lc.call_llm("prompt", "sk-ant-bad", provider_key="anthropic")
    assert text is None
    assert "HTTP 401" in status
    assert len(calls) == 1  # 후보 모델을 순회하지 않고 즉시 중단


def test_gemini_thought_parts_excluded_from_report():
    """thinking 모델의 사고 요약이 리포트 본문으로 새어나오면 안 된다."""
    from picqa.report.llm_client import PROVIDERS, _extract_text
    payload = {"candidates": [{"content": {"parts": [
        {"text": "사용자가 원하는 건... Cpk = 0.2110779, NU_pct = 4.45207", "thought": True},
        {"text": "## 종합 진단\n네 개 웨이퍼 중 W03이 가장 취약합니다."},
    ]}}]}
    out = _extract_text(PROVIDERS["gemini"], payload)
    assert out.startswith("## 종합 진단")
    assert "0.2110779" not in out


def test_prompt_rounds_numbers_and_forbids_table_echo():
    from picqa.report.insight import _build_prompt
    cap = pd.DataFrame([{"Wafer": "W03", "Band": "O", "Label": "Vπ", "Unit": "V",
                         "n": 24, "Mean": 20.184649123, "Std": 1.23456789,
                         "NU_pct": 63.326206, "CV_pct": 38.043594,
                         "Cpk": 0.860157, "Grade": "incapable", "Metric": "Vpi_V"}])
    prompt = _build_prompt(cap, "기초 판정 텍스트")
    assert "20.185" in prompt and "20.184649123" not in prompt   # 반올림 적용
    assert "63.3" in prompt and "63.326206" not in prompt
    assert "나열하지 마세요" in prompt and "## 종합 진단" in prompt


def test_output_token_budget_is_generous():
    """thinking 모델은 사고 토큰이 출력 예산을 함께 소모하므로 넉넉해야 한다."""
    from picqa.report.llm_client import MAX_OUTPUT_TOKENS
    assert MAX_OUTPUT_TOKENS >= 4000
