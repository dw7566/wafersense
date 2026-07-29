"""합성 계측 데이터 생성기 — WaferSense 검증용.

실제 OIO 형식과 동일한 구조의 MZM 계측 XML을 난수로 생성한다.
웨이퍼별로 서로 다른 공정 상태를 부여할 수 있고, 특정 웨이퍼의 특정
세션에 **장비 문제(프로브 접촉 실패)** 를 주입할 수 있다.

사용:
    python tools/make_synthetic_data.py --out data_synthetic --seed 42

생성 구조:
    data_synthetic/SYNTH01/<Wafer>/<Session>/SYNTH01_<Wafer>_(c,r)_LION1_DCM_LMZO.xml
"""
from __future__ import annotations

import argparse
import random
from pathlib import Path

import numpy as np

# ---------------------------------------------------------------- 웨이퍼 시나리오
# nominal_*  : 웨이퍼 중심값
# spread_*   : 다이 간 산포(표준편차)
# 각 값은 실제 HY202103 데이터셋의 범위를 참고해 설정
WAFERS: dict[str, dict] = {
    "W01": dict(label="정상 — 관리 상태",
                slope=-210.0, slope_spread=8.0,
                peak_il=-7.6, il_spread=0.25,
                fsr=5.05, fsr_spread=0.04,
                leak_na=210.0, fail_session=None),
    "W02": dict(label="정상 — 산포 약간 큼",
                slope=-198.0, slope_spread=16.0,
                peak_il=-8.2, il_spread=0.45,
                fsr=5.02, fsr_spread=0.07,
                leak_na=195.0, fail_session=None),
    "W03": dict(label="변조 효율 열화 (공정 이상)",
                slope=-140.0, slope_spread=34.0,
                peak_il=-8.0, il_spread=0.40,
                fsr=5.00, fsr_spread=0.06,
                leak_na=180.0, fail_session=None),
    "W04": dict(label="장비 문제 주입 — 첫 세션 접촉 실패",
                slope=-205.0, slope_spread=9.0,
                peak_il=-7.8, il_spread=0.28,
                fsr=5.03, fsr_spread=0.05,
                leak_na=205.0, fail_session=0),   # 0번째 세션 전체를 실패시킴
}

SESSIONS = ["20260714_091500", "20260716_143000"]
DIES = [(-2, -1), (-1, -2), (-1, 0), (0, -1), (0, 0), (0, 1),
        (1, 0), (1, 1), (2, -1), (2, 1), (-2, 1), (1, -2)]

N_POINTS = 500          # 스윕 포인트 수 (원본 대비 축소 — 파일 크기 절감)
WL_START, WL_STOP = 1280.0, 1340.0
BIASES = [0.0, -0.5, -1.0, -1.5, -2.0]


def _fmt(arr: np.ndarray, digits: int = 6) -> str:
    return ",".join(f"{v:.{digits}f}" for v in arr)


def make_sweep(rng: np.random.Generator, *, fsr: float, slope_pm_v: float,
               peak_il: float, bias: float, dead: bool) -> tuple[np.ndarray, np.ndarray]:
    """MZI 투과 스펙트럼 1개를 생성한다.

    dead=True 이면 프로브 접촉 실패를 모사한다: 바이어스를 걸어도 스펙트럼이
    이동하지 않고(변조 없음), 광 응답 자체는 정상이다. 실제 접촉 불량에서
    관측되는 양상과 같다.
    """
    wl = np.linspace(WL_START, WL_STOP, N_POINTS)

    # 바이어스에 의한 노치 이동 (pm/V → nm/V)
    shift_nm = 0.0 if dead else (slope_pm_v / 1000.0) * bias
    phase = 2 * np.pi * (wl - shift_nm) / fsr

    # cos^2 간섭 + 그레이팅 커플러 엔벨로프(2차 다항)
    contrast = 0.985
    t_lin = 1.0 - contrast * np.sin(phase / 2.0) ** 2
    t_lin = np.clip(t_lin, 1e-5, None)

    center = (WL_START + WL_STOP) / 2
    envelope = peak_il - 0.0042 * (wl - center) ** 2      # dB
    il = envelope + 10.0 * np.log10(t_lin)

    il += rng.normal(0.0, 0.02, wl.size)                  # 측정 노이즈
    return wl, il


def make_iv(rng: np.random.Generator, *, leak_na: float,
            dead: bool) -> tuple[np.ndarray, np.ndarray]:
    """IV 곡선. dead=True 이면 전류가 노이즈 플로어(수백 pA)에 머문다."""
    v = np.linspace(-2.0, 1.0, 13)
    if dead:
        # 접촉 실패: 다이오드 거동이 사라지고 누설만 잔류
        i = rng.normal(-1.2e-10, 1.5e-11, v.size)
    else:
        i_sat = leak_na * 1e-9
        i = i_sat * (np.exp(v / 0.0259 / 1.6) - 1.0)
        i = np.clip(i, -i_sat * 1.15, 2.0e-3)
        i += rng.normal(0.0, abs(i_sat) * 0.02, v.size)
    return v, i


def build_xml(*, batch: str, wafer: str, die: tuple[int, int], session: str,
              rng: np.random.Generator, cfg: dict, dead: bool) -> str:
    fsr = float(rng.normal(cfg["fsr"], cfg["fsr_spread"]))
    slope = float(rng.normal(cfg["slope"], cfg["slope_spread"]))
    peak_il = float(rng.normal(cfg["peak_il"], cfg["il_spread"]))

    sweeps_xml = []
    for bias in BIASES:
        wl, il = make_sweep(rng, fsr=fsr, slope_pm_v=slope, peak_il=peak_il,
                            bias=bias, dead=dead)
        sweeps_xml.append(f"""          <WavelengthSweep Attenuation="0.0" DCBias="{bias}" DCBiasUnit="VoltageUnit( SI_conversion_rate=1.0, symbol='V' )" Power="-1.0" PowerUnit="dBPowerUnit( SI_conversion_rate=1.0, symbol='dBm' )">
            <L Unit="LengthUnit( SI_conversion_rate=1e-09, symbol='nm' )" py:pytype="str">{_fmt(wl, 4)}</L>
            <IL py:pytype="str">{_fmt(il)}</IL>
          </WavelengthSweep>""")

    v, i = make_iv(rng, leak_na=cfg["leak_na"], dead=dead)
    iv_xml = f"""          <IVMeasurement>
            <Voltage Unit="VoltageUnit( SI_conversion_rate=1.0, symbol='V' )" py:pytype="str">{_fmt(v, 3)}</Voltage>
            <Current Unit="CurrentUnit( SI_conversion_rate=1.0, symbol='A' )" py:pytype="str">{",".join(f"{x:.6e}" for x in i)}</Current>
          </IVMeasurement>"""

    col, row = die
    return f"""<?xml version="1.0" encoding="utf-8"?>
<OIOMeasurement xmlns:py="http://codespeak.net/lxml/objectify/pytype" xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" CreationDate="{session}" Operator="synthetic">
  <TestSiteInfo Batch="{batch}" DieColumn="{col}" DieRow="{row}" Maskset="LION1" TestSite="DCM_LMZO" Wafer="{wafer}"/>
  <ToolInfo>
    <Tool IDN="SYNTHETIC-GENERATOR" Name="Tester"/>
  </ToolInfo>
  <ElectroOpticalMeasurements>
    <ModulatorSite Operator="synthetic">
      <Modulator Designer="synthetic" Name="MZMOTE_LULAB_380_500">
        <DesignDescription py:pytype="str">Synthetic lumped MZ modulator test structure</DesignDescription>
        <DeviceInfo Name="MZMOTE_LULAB_380_500">
          <DesignParameters>
            <DesignParameter Name="Design wavelength" Symbol="WL" Unit="LengthUnit( SI_conversion_rate=1e-09, symbol='nm' )" py:pytype="int">1310</DesignParameter>
          </DesignParameters>
        </DeviceInfo>
        <PortCombo>
{iv_xml}
{chr(10).join(sweeps_xml)}
        </PortCombo>
      </Modulator>
    </ModulatorSite>
  </ElectroOpticalMeasurements>
</OIOMeasurement>
"""


def main() -> None:
    ap = argparse.ArgumentParser(description="WaferSense 검증용 합성 계측 데이터 생성")
    ap.add_argument("--out", default="data_synthetic", help="출력 폴더")
    ap.add_argument("--batch", default="SYNTH01", help="로트 ID")
    ap.add_argument("--seed", type=int, default=42, help="난수 시드 (재현성)")
    args = ap.parse_args()

    rng = np.random.default_rng(args.seed)
    random.seed(args.seed)
    root = Path(args.out) / args.batch
    n_files = n_dead = 0

    print(f"합성 데이터 생성 — 시드 {args.seed}")
    for wafer, cfg in WAFERS.items():
        for s_idx, session in enumerate(SESSIONS):
            dead_session = cfg["fail_session"] == s_idx
            out_dir = root / wafer / session
            out_dir.mkdir(parents=True, exist_ok=True)
            for die in DIES:
                xml = build_xml(batch=args.batch, wafer=wafer, die=die,
                                session=session, rng=rng, cfg=cfg,
                                dead=dead_session)
                fname = f"{args.batch}_{wafer}_({die[0]},{die[1]})_LION1_DCM_LMZO.xml"
                (out_dir / fname).write_text(xml, encoding="utf-8")
                n_files += 1
                n_dead += int(dead_session)
            flag = "  ← 장비 문제 주입 (접촉 실패)" if dead_session else ""
            print(f"  {wafer} / {session} — {len(DIES)}개{flag}")
        print(f"    └ {cfg['label']}")

    size_mb = sum(f.stat().st_size for f in root.rglob('*.xml')) / 1e6
    print(f"\n총 {n_files}개 파일 ({size_mb:.1f} MB) → {root}")
    print(f"이 중 {n_dead}개가 접촉 실패 상태입니다 (정답: W04 / {SESSIONS[0]}).")


if __name__ == "__main__":
    main()
