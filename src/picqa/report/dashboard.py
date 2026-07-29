"""Single-file HTML dashboard for WaferSense results.

Reuses :func:`picqa.viz.wafer_map.plot_wafermap` for the per-group maps and
embeds everything (figures base64-inlined) into one self-contained HTML page:
quality summary cards, the natural-language insight, the capability table,
wafer maps, and the full non-PASS flag list.
"""
from __future__ import annotations

import base64
import html
from pathlib import Path

import numpy as np
import pandas as pd

from picqa.quality import DEAD, PASS, SUSPECT
from picqa.viz.wafer_map import plot_wafermap

_GRADE_COLOR = {"stable": "#1a7f37", "marginal": "#b58900",
                "incapable": "#c0392b", "n/a": "#7f8c8d"}
_STATUS_COLOR = {PASS: "#1a7f37", SUSPECT: "#b58900", DEAD: "#c0392b"}


def _esc(x: object) -> str:
    return html.escape(str(x))


def build_dashboard(
    features: pd.DataFrame,
    capability: pd.DataFrame,
    insight_text: str,
    out_html: str | Path,
    *,
    map_metrics: list[str] | None = None,
    group_by: list[str] | None = None,
) -> Path:
    """Write the dashboard and return its path.

    ``features`` must carry ``Quality``/``QualityReason`` columns
    (see :func:`picqa.quality.apply_quality`).
    """
    out_html = Path(out_html)
    out_html.parent.mkdir(parents=True, exist_ok=True)
    png_dir = out_html.parent / "png"
    map_metrics = map_metrics or ["PeakIL_dB", "Vpi_V"]
    group_by = [c for c in (group_by or ["Wafer", "Band"]) if c in features.columns]

    n_total = len(features)
    n_dead = int((features["Quality"] == DEAD).sum())
    n_suspect = int((features["Quality"] == SUSPECT).sum())
    n_pass = n_total - n_dead - n_suspect
    usable = features[features["Quality"] != DEAD]

    # ---- wafer maps via picqa.viz (statistics use usable rows only) ----
    figs: list[tuple[str, str]] = []
    for key, df in usable.groupby(group_by):
        key = key if isinstance(key, tuple) else (key,)
        name = "_".join(str(k) for k in key)
        for metric in map_metrics:
            if metric not in df.columns or df[metric].astype(float).notna().sum() == 0:
                continue
            path = plot_wafermap(df, metric, png_dir / f"{name}_{metric}.png",
                                 title=f"{' '.join(map(str, key))} — {metric}")
            figs.append((f"{' '.join(map(str, key))} · {metric}",
                         base64.b64encode(path.read_bytes()).decode()))

    # ---- capability table rows ----
    cap_rows = []
    for _, r in capability.iterrows():
        grade = str(r["Grade"])
        group = " ".join(_esc(r[c]) for c in group_by if c in capability.columns)
        cpk_txt = f"{r['Cpk']:.2f}" if np.isfinite(r["Cpk"]) else "-"
        cap_rows.append(
            f"<tr><td>{group}</td><td>{_esc(r['Label'])}</td><td>{int(r['n'])}</td>"
            f"<td>{r['Mean']:.3g}</td><td>{r['NU_pct']:.1f}%</td>"
            f"<td>{r['CV_pct']:.1f}%</td>"
            f"<td style='color:{_GRADE_COLOR[grade]};font-weight:700'>"
            f"{cpk_txt} · {_esc(grade)}</td></tr>")

    flag_rows = []
    flagged = features[features["Quality"] != PASS]
    for _, r in flagged.iterrows():
        flag_rows.append(
            f"<tr><td>{_esc(r.get('Wafer', ''))}</td><td>{_esc(r.get('Die', ''))}</td>"
            f"<td>{_esc(r.get('Band', ''))}</td>"
            f"<td style='color:{_STATUS_COLOR[str(r['Quality'])]}'>{_esc(r['Quality'])}</td>"
            f"<td>{_esc(r['QualityReason'])}</td></tr>")

    maps_html = "".join(
        f"<figure><img src='data:image/png;base64,{b64}' alt='{_esc(t)}'/>"
        f"<figcaption>{_esc(t)}</figcaption></figure>" for t, b64 in figs)

    page = f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"/>
<title>WaferSense Report</title><style>
 body{{font-family:'Segoe UI',sans-serif;margin:0;background:#f5f6f8;color:#222}}
 header{{background:#101820;color:#fff;padding:26px 36px}}
 header h1{{margin:0;font-size:24px}} header p{{margin:6px 0 0;color:#9fb3c8}}
 main{{max-width:1180px;margin:0 auto;padding:26px 20px}}
 .cards{{display:flex;gap:14px;flex-wrap:wrap;margin-bottom:24px}}
 .card{{background:#fff;border-radius:10px;padding:16px 22px;box-shadow:0 1px 4px rgba(0,0,0,.08);min-width:150px}}
 .card b{{display:block;font-size:26px}} .card span{{color:#666;font-size:13px}}
 section{{background:#fff;border-radius:10px;padding:20px 24px;margin-bottom:22px;box-shadow:0 1px 4px rgba(0,0,0,.08)}}
 h2{{margin-top:0;font-size:17px;border-bottom:2px solid #eef;padding-bottom:8px}}
 table{{border-collapse:collapse;width:100%;font-size:13.5px}}
 th,td{{border-bottom:1px solid #e5e8ee;padding:7px 10px;text-align:left}}
 th{{background:#f0f3f8}}
 pre{{white-space:pre-wrap;background:#0f172a;color:#d7e3f4;padding:18px;border-radius:8px;font-size:13.5px;line-height:1.7}}
 .maps{{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:14px}}
 figure{{margin:0}} figure img{{width:100%;border:1px solid #e2e6ec;border-radius:8px}}
 figcaption{{font-size:12.5px;color:#555;margin-top:4px}}
</style></head><body>
<header><h1>WaferSense — 웨이퍼 계측 신뢰성·공정능력 리포트</h1>
<p>picqa v1.8 기반 · 측정 레코드 {n_total}개</p></header>
<main>
<div class="cards">
 <div class="card"><b style="color:#1a7f37">{n_pass}</b><span>PASS — 통계 반영</span></div>
 <div class="card"><b style="color:#b58900">{n_suspect}</b><span>SUSPECT — 재측정 검토</span></div>
 <div class="card"><b style="color:#c0392b">{n_dead}</b><span>DEAD — 자동 제외</span></div>
 <div class="card"><b>{usable[group_by].drop_duplicates().shape[0] if group_by else 1}</b><span>분석 그룹 (웨이퍼×밴드)</span></div>
</div>
<section><h2>AI 분석 리포트</h2><pre>{_esc(insight_text)}</pre></section>
<section><h2>그룹별 공정능력 지표 (NU / CV / Cpk)</h2>
<table><tr><th>Group</th><th>Metric</th><th>n</th><th>Mean</th>
<th>NU</th><th>CV</th><th>Cpk · 판정</th></tr>{''.join(cap_rows)}</table></section>
<section><h2>웨이퍼맵 (DEAD 제외 데이터 기준)</h2>
<div class="maps">{maps_html}</div></section>
<section><h2>품질 플래그 상세 (PASS 제외 전체)</h2>
<table><tr><th>Wafer</th><th>Die</th><th>Band</th><th>Status</th><th>Reason</th></tr>
{''.join(flag_rows) or '<tr><td colspan=5>플래그 없음</td></tr>'}</table></section>
</main></body></html>"""
    out_html.write_text(page, encoding="utf-8")
    return out_html
