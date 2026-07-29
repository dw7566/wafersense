"""WaferSense GUI — Streamlit 기반 웨이퍼 계측 분석 대시보드.

실행:
    streamlit run app.py

picqa 라이브러리를 그대로 호출하므로 CLI(`picqa wafersense`)와 동일한 결과를
내며, GUI에서는 임계값·규격을 실시간으로 바꿔가며 재분석할 수 있다.
"""
from __future__ import annotations

import io
import os
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

from picqa.analysis.capability import (
    SPEC_BOOK, Spec, add_derived_metrics, capability_summary, cpk_grade,
)
from picqa.extract.mzm import extract_mzm_features
from picqa.io.xml_parser import parse_directory
from picqa.quality import DEAD, PASS, SUSPECT, apply_quality, usable_only
from picqa.report.insight import llm_insight, rule_based_insight
from picqa.viz.wafer_map import plot_wafermap

st.set_page_config(page_title="WaferSense", page_icon="◎", layout="wide")

# --------------------------------------------------------------- styling
st.markdown("""
<style>
 .block-container {padding-top: 2.2rem; max-width: 1400px;}
 h1 {font-size: 2.1rem !important;}
 div[data-testid="stMetricValue"] {font-size: 2.2rem;}
 .stTabs [data-baseweb="tab"] {font-size: 1.02rem; padding: 0.4rem 1.1rem;}
 .insight-box {background:#0f172a; color:#d7e3f4; padding:20px 24px;
   border-radius:10px; white-space:pre-wrap; line-height:1.75; font-size:0.95rem;}
</style>
""", unsafe_allow_html=True)


# ---------------------------------------------------------------- cached
@st.cache_data(show_spinner=False)
def load_measurements(data_dir: str):
    """XML 파싱은 비싸므로 캐시. 임계값을 바꿔도 재파싱하지 않는다."""
    return parse_directory(data_dir)


@st.cache_data(show_spinner=False)
def extract(_measurements, data_dir: str) -> pd.DataFrame:
    return add_derived_metrics(extract_mzm_features(_measurements))


# ------------------------------------------------------------- sidebar
st.sidebar.title("◎ WaferSense")
st.sidebar.caption("picqa v1.9 · 계측 신뢰성 · 공정능력")

data_dir = st.sidebar.text_input("데이터 폴더", value="data/HY202103")

st.sidebar.subheader("판별 임계값")
slope_th = st.sidebar.slider(
    "튜닝 슬로프 하한 (pm/V)", 0.0, 100.0, 30.0, 5.0,
    help="이 값 미만이면서 누설도 낮으면 접촉 실패로 판정")
leak_th = st.sidebar.slider(
    "누설전류 하한 (pA)", 0.0, 5000.0, 1000.0, 100.0,
    help="두 조건이 동시에 성립할 때만 DEAD — 광 응답이 있으면 접촉은 살아있다")

st.sidebar.subheader("규격 한계 (Spec)")
st.sidebar.caption("제품 스펙 시트 값으로 교체하세요")
il_lsl = st.sidebar.number_input("Peak IL 하한 (dB)", value=-13.0, step=0.5)
slope_lsl = st.sidebar.number_input("Tuning Slope 하한 (pm/V)", value=100.0, step=10.0)
vpi_usl = st.sidebar.number_input("Vπ 상한 (V)", value=40.0, step=1.0)

st.sidebar.subheader("AI 리포트")
api_key = st.sidebar.text_input("ANTHROPIC_API_KEY", type="password",
                                help="비워두면 규칙 기반 리포트로 동작합니다")

run = st.sidebar.button("분석 실행", type="primary", width='stretch')


# ---------------------------------------------------------------- header
st.title("WaferSense — 웨이퍼 계측 신뢰성 · 공정능력 분석")
st.caption("계측 데이터의 신뢰성을 먼저 판별하고, 규격 대비 산포로 공정능력을 평가합니다.")

if not run and "features" not in st.session_state:
    st.info("왼쪽에서 데이터 폴더를 지정하고 **분석 실행**을 누르세요.")
    st.markdown("""
**파이프라인**

1. **Parse** — OIO 계측 XML 파싱, 밴드(O/C) 자동 판별
2. **Extract** — FSR · 튜닝 슬로프 · Peak IL · 누설전류 추출
3. **Quality** — `PASS` / `SUSPECT` / `DEAD` 3등급 판별 (사유 기록)
4. **Capability** — 웨이퍼×밴드별 NU / CV / Cpk 산출
5. **Report** — 자연어 분석 리포트 생성
    """)
    st.stop()

# ----------------------------------------------------------------- run
if run:
    if not Path(data_dir).exists():
        st.error(f"폴더를 찾을 수 없습니다: {data_dir}")
        st.stop()

    prog = st.progress(0.0, text="계측 파일 파싱 중...")
    measurements = load_measurements(data_dir)
    prog.progress(0.35, text=f"{len(measurements)}건 파싱 완료 — 특징 추출 중...")

    features = extract(measurements, data_dir)
    prog.progress(0.6, text=f"{len(features)}건 추출 완료 — 신뢰성 판별 중...")

    features = apply_quality(measurements, features,
                             slope_threshold_pm_per_v=slope_th,
                             leakage_threshold_pa=leak_th)
    prog.progress(0.85, text="공정능력 지표 산출 중...")

    spec_book = dict(SPEC_BOOK)
    spec_book["PeakIL_dB"] = Spec(lsl=il_lsl, unit="dB", label="Peak IL")
    spec_book["TuningSlope_pm_per_V"] = Spec(lsl=slope_lsl, unit="pm/V",
                                             label="Tuning Slope |dλ/dV|")
    spec_book["Vpi_V"] = Spec(usl=vpi_usl, unit="V", label="Vπ")

    capability = capability_summary(usable_only(features), spec_book=spec_book)
    prog.progress(1.0, text="완료")
    prog.empty()

    st.session_state.update(features=features, capability=capability,
                            n_meas=len(measurements))

features: pd.DataFrame = st.session_state["features"]
capability: pd.DataFrame = st.session_state["capability"]

n_total = len(features)
n_dead = int((features["Quality"] == DEAD).sum())
n_suspect = int((features["Quality"] == SUSPECT).sum())
n_pass = n_total - n_dead - n_suspect

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("파싱 측정", f"{st.session_state['n_meas']:,}")
c2.metric("MZM 레코드", f"{n_total}")
c3.metric("PASS", f"{n_pass}", help="통계에 반영")
c4.metric("SUSPECT", f"{n_suspect}", help="통계 포함, 재측정 검토")
c5.metric("DEAD", f"{n_dead}", delta=f"-{n_dead}", delta_color="inverse",
          help="통계에서 자동 제외")

tabs = st.tabs(["공정능력", "웨이퍼맵", "품질 플래그", "AI 리포트", "원본 데이터"])

# ------------------------------------------------------------ 공정능력
with tabs[0]:
    if capability.empty:
        st.warning("유효 데이터가 없습니다. 임계값을 완화해 보세요.")
    else:
        st.subheader("웨이퍼 × 밴드별 공정능력 지표")
        st.caption("Cpk ≥ 1.33 안정 · 1.00–1.33 주의 · < 1.00 부적합 "
                   "— 평균이 정상이어도 산포가 크면 부적합입니다.")

        show = capability[["Wafer", "Band", "Label", "n", "Mean", "Std",
                           "NU_pct", "CV_pct", "Cpk", "Grade"]].copy()

        def color_grade(v):
            return {"stable": "color:#1a7f37;font-weight:700",
                    "marginal": "color:#b58900;font-weight:700",
                    "incapable": "color:#c0392b;font-weight:700"}.get(v, "")

        st.dataframe(
            show.style.map(color_grade, subset=["Grade"])
                .format({"Mean": "{:.3g}", "Std": "{:.3g}",
                         "NU_pct": "{:.1f}%", "CV_pct": "{:.1f}%",
                         "Cpk": "{:.2f}"}),
            width='stretch', hide_index=True, height=420)

        worst = capability.loc[capability["Cpk"].idxmin()]
        st.error(f"**최우선 점검 대상** — {worst['Wafer']} {worst['Band']}밴드의 "
                 f"{worst['Label']} (Cpk {worst['Cpk']:.2f}, {worst['Grade']}). "
                 f"NU {worst['NU_pct']:.1f}% / CV {worst['CV_pct']:.1f}%")

# ------------------------------------------------------------- 웨이퍼맵
with tabs[1]:
    usable = usable_only(features)
    groups = sorted({(w, b) for w, b in zip(usable["Wafer"], usable["Band"])})
    if not groups:
        st.warning("표시할 데이터가 없습니다.")
    else:
        col_a, col_b = st.columns(2)
        gsel = col_a.selectbox("그룹", groups,
                               format_func=lambda g: f"{g[0]} · {g[1]}밴드")
        metric = col_b.selectbox(
            "지표", ["PeakIL_dB", "TuningSlope_pm_per_V", "Vpi_V", "FSR_nm"])

        sub = usable[(usable["Wafer"] == gsel[0]) & (usable["Band"] == gsel[1])]
        tmp = Path("/tmp/ws_gui_map.png")
        plot_wafermap(sub, metric, tmp,
                      title=f"{gsel[0]} {gsel[1]}밴드 — {metric}")
        st.image(str(tmp), width=620)
        st.caption("DEAD 판정 다이는 제외된 상태입니다.")

# ---------------------------------------------------------- 품질 플래그
with tabs[2]:
    flagged = features[features["Quality"] != PASS]
    if flagged.empty:
        st.success("플래그된 측정이 없습니다.")
    else:
        st.subheader("세션 단위 집계")
        st.caption("무효가 특정 세션에 몰려 있다면 소자 불량이 아니라 "
                   "해당 측정 세션의 장비·프로브 문제입니다.")
        agg = (flagged.groupby(["Wafer", "Session", "QualityReason"])
               .size().reset_index(name="건수"))
        total = (features.groupby(["Wafer", "Session"]).size()
                 .reset_index(name="세션 전체"))
        agg = agg.merge(total, on=["Wafer", "Session"])
        agg["비율"] = (agg["건수"] / agg["세션 전체"] * 100).round(0).astype(int).astype(str) + "%"
        st.dataframe(agg, width='stretch', hide_index=True)

        for _, r in agg.iterrows():
            if r["건수"] == r["세션 전체"]:
                st.warning(f"**{r['Wafer']} · {r['Session']}** 세션은 "
                           f"{r['세션 전체']}건 전량이 {r['QualityReason']}입니다 — "
                           f"세션 단위 장비 오류로 판단됩니다.")

        st.subheader("개별 레코드")
        st.dataframe(
            flagged[["Wafer", "Session", "Die", "Band", "Quality", "QualityReason",
                     "dLambda_dV_pm_per_V", "I_at_-1V_pA"]],
            width='stretch', hide_index=True, height=320)

# ------------------------------------------------------------ AI 리포트
with tabs[3]:
    st.subheader("자연어 분석 리포트")
    if api_key:
        st.caption("Claude API 사용 — 집계된 공정능력 표만 전송되며 "
                   "원시 측정 데이터는 전송되지 않습니다.")
    else:
        st.caption("API 키가 없어 규칙 기반 엔진으로 생성합니다. "
                   "왼쪽에 키를 입력하면 심화 리포트가 생성됩니다.")

    if st.button("리포트 생성", type="primary"):
        with st.spinner("리포트 생성 중..."):
            if api_key:
                os.environ["ANTHROPIC_API_KEY"] = api_key
                text = llm_insight(features, capability)
            else:
                text = rule_based_insight(features, capability)
        st.session_state["insight"] = text

    if "insight" in st.session_state:
        st.markdown(f'<div class="insight-box">{st.session_state["insight"]}</div>',
                    unsafe_allow_html=True)
        st.download_button("리포트 저장 (.txt)", st.session_state["insight"],
                           file_name="wafersense_insight.txt")

# ---------------------------------------------------------- 원본 데이터
with tabs[4]:
    st.dataframe(features, width='stretch', height=480)
    col1, col2 = st.columns(2)
    col1.download_button("features_quality.csv",
                         features.to_csv(index=False).encode("utf-8-sig"),
                         file_name="features_quality.csv", width='stretch')
    col2.download_button("capability_summary.csv",
                         capability.to_csv(index=False).encode("utf-8-sig"),
                         file_name="capability_summary.csv", width='stretch')
