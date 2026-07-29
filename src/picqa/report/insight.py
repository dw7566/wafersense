"""Natural-language insight generation for WaferSense results.

Two engines:

1. :func:`rule_based_insight` — deterministic Korean summary, always available
2. :func:`llm_insight` — if ``ANTHROPIC_API_KEY`` is set, sends the
   **aggregated capability table only** (never raw data) to the Claude API
   for an enriched report; silently falls back to the rule-based engine.
"""
from __future__ import annotations

import json
import os

import numpy as np
import pandas as pd

from picqa.quality import DEAD, SUSPECT
from picqa.report.llm_client import call_llm, detect_provider

_GRADE_KO = {"stable": "안정", "marginal": "주의", "incapable": "부적합", "n/a": "판정불가"}


def _fmt(v: float, d: int = 2) -> str:
    return f"{v:.{d}f}" if np.isfinite(v) else "-"


def rule_based_insight(features: pd.DataFrame, capability: pd.DataFrame) -> str:
    n_total = len(features)
    n_dead = int((features["Quality"] == DEAD).sum())
    n_suspect = int((features["Quality"] == SUSPECT).sum())
    n_pass = n_total - n_dead - n_suspect

    lines = ["[데이터 신뢰성]",
             f"총 {n_total}개 측정 중 정상 {n_pass}개, 주의 {n_suspect}개, "
             f"무효(dead run) {n_dead}개를 판별했습니다. 무효 데이터는 통계에서 자동 제외되었습니다."]
    if n_dead:
        top = (features.loc[features["Quality"] == DEAD, "QualityReason"]
               .str.split("(").str[0].value_counts())
        lines.append("무효 사유 분포: " + ", ".join(f"{k} {v}건" for k, v in top.items()) + ".")

    lines += ["", "[그룹별 공정능력 판정]"]
    group_cols = [c for c in capability.columns
                  if c not in ("Metric", "Label", "Unit", "n", "Mean", "Std",
                               "NU_pct", "CV_pct", "Cpk", "Grade")]
    worst = None
    for key, df in capability.groupby(group_cols):
        key = key if isinstance(key, tuple) else (key,)
        name = " ".join(str(k) for k in key)
        parts = []
        for _, r in df.iterrows():
            if not np.isfinite(r["Cpk"]):
                continue
            parts.append(f"{r['Label']} Cpk {_fmt(r['Cpk'])} ({_GRADE_KO[r['Grade']]})")
            if worst is None or r["Cpk"] < worst[2]:
                worst = (name, r["Label"], float(r["Cpk"]))
        if parts:
            lines.append(f"- {name}: " + " / ".join(parts))

    lines += ["", "[권고 사항]"]
    if worst and worst[2] < 1.33:
        lines.append(
            f"가장 취약한 항목은 {worst[0]} 그룹의 {worst[1]}(Cpk {_fmt(worst[2])})입니다. "
            f"규격 이탈이 아직 관측되지 않았더라도 산포 폭 기준으로 이탈 발생이 "
            f"통계적으로 예상되는 수준이므로, 해당 그룹의 공정 조건 점검을 권고합니다.")
    else:
        lines.append("모든 항목이 Cpk 1.33 이상으로, 현재 산포는 관리 상태에 있습니다.")
    if n_suspect:
        lines.append(f"주의(SUSPECT) 등급 {n_suspect}건은 통계에는 포함했으나 "
                     f"재측정 검토 대상입니다.")
    return "\n".join(lines)



def _round_table(capability: pd.DataFrame) -> list[dict]:
    """LLM에 넘길 표. 부동소수점 자릿수를 줄여 토큰을 아끼고,
    모델이 원본 수치를 그대로 받아쓰려는 유혹을 줄인다."""
    df = capability.copy()
    for col, digits in (("Mean", 3), ("Std", 3), ("NU_pct", 1),
                        ("CV_pct", 1), ("Cpk", 2)):
        if col in df.columns:
            df[col] = df[col].astype(float).round(digits)
    keep = [c for c in ("Wafer", "Band", "Label", "Unit", "n",
                        "Mean", "NU_pct", "CV_pct", "Cpk", "Grade")
            if c in df.columns]
    return df[keep].replace({np.nan: None}).to_dict(orient="records")


def _build_prompt(capability: pd.DataFrame, base: str) -> str:
    """분석 리포트 생성 프롬프트.

    수치 나열이 아니라 **해석**을 요구한다. 표를 그대로 받아쓰면
    규칙 기반 리포트보다 나을 게 없기 때문이다.
    """
    table = json.dumps(_round_table(capability), ensure_ascii=False)
    return f"""당신은 반도체·포토닉스 공정 데이터를 분석하는 시니어 공정 엔지니어입니다.
아래 웨이퍼 계측 공정능력 통계를 바탕으로, 공정팀에 보고할 한국어 분석 리포트를 작성하세요.

[데이터]
{table}

[이미 계산된 기초 판정]
{base}

[작성 규칙]
1. 아래 네 개 제목을 그대로 사용해 서술형으로 작성합니다.
   ## 종합 진단
   ## 주요 관찰
   ## 원인 가설
   ## 권고 조치
2. 데이터를 그대로 나열하지 마세요. 표나 JSON을 다시 출력하지 마세요.
   수치는 근거로 필요한 것만 문장 안에 인용합니다 (예: "Cpk 0.28").
3. 제공된 수치만 사용하고, 없는 값을 지어내지 마세요.
4. 다음 해석 기준을 적용합니다.
   - Cpk >= 1.33 안정 / 1.00~1.33 주의 / < 1.00 부적합
   - 평균이 규격 안이어도 산포(NU, CV)가 크면 향후 이탈이 예상됩니다.
   - 같은 웨이퍼에서 광학 지표(Peak IL)는 양호한데 전기·변조 지표
     (Tuning Slope, Vpi)만 나쁘면 광 경로가 아닌 전극·도핑 쪽 문제를 시사합니다.
5. "원인 가설"은 단정하지 말고 가능성으로 서술하며, 확인 방법을 함께 제시합니다.
6. 전체 700자 내외. 마크다운 표는 쓰지 마세요."""


def generate_insight(
    features: pd.DataFrame,
    capability: pd.DataFrame,
    *,
    api_key: str | None = None,
    model: str | None = None,
    provider_key: str | None = None,
    base_url: str | None = None,
) -> tuple[str, str]:
    """``(리포트 텍스트, 상태)`` 를 반환한다.

    ``api_key`` 만 넘기면 키 접두사로 제공자를 자동 판별한다
    (Anthropic / Gemini / OpenAI / OpenRouter, 그 외는 OpenAI 호환으로 시도).

    상태 값:

    * ``"rule"``                   — 키 미입력, 규칙 기반
    * ``"llm:<제공자>/<모델>"``      — LLM 호출 성공
    * ``"llm-failed: ..."``        — 호출 실패, 규칙 기반 텍스트로 대체

    실패를 조용히 삼키지 않는다. 잘못된 키·모델 ID·네트워크 차단이
    "키를 안 넣은 것"과 구분되지 않으면 사용자가 원인을 알 수 없다.
    """
    base = rule_based_insight(features, capability)
    key = (api_key if api_key is not None else os.environ.get("ANTHROPIC_API_KEY", "")).strip()
    if not key:
        return base, "rule"

    prompt = _build_prompt(capability, base)

    text, status = call_llm(prompt, key, model=model,
                            provider_key=provider_key, base_url=base_url)
    return (text if text else base), status


def llm_insight(features: pd.DataFrame, capability: pd.DataFrame,
                model: str | None = None) -> str:
    """하위 호환용 래퍼 — 텍스트만 반환한다."""
    return generate_insight(features, capability, model=model)[0]
