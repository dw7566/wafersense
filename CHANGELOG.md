# Changelog

## [1.9.0] — WaferSense: reliability grading & process capability
- **New `picqa.quality` subpackage** — three-grade dead-run detection.
  Every feature row is tagged `PASS` / `SUSPECT` / `DEAD` together with an
  auditable reason; nothing is deleted, so the filtering itself can be
  reviewed.
  - Raw layer: empty/NaN sweeps, flat optical response (<1 dB dynamic
    range), non-physical insertion loss (>+5 dB), missing or all-zero IV
  - Feature layer: refines `analysis/outlier.py`'s failed-contact rule from
    OR to **AND** (tuning slope *and* leakage both at the noise floor). A
    device that is optically modulating is no longer mis-flagged just for
    low leakage.
- **New `picqa.analysis.capability`** — per (Wafer, Band) **NU / CV / Cpk**
  against a configurable `SPEC_BOOK`, plus a derived
  `Vpi_V = FSR * 500 / |dLambda/dV|` metric. Grades follow the industry
  convention: >=1.33 stable, 1.00-1.33 marginal, <1.00 incapable.
- **New `picqa.report.insight`** — Korean natural-language analysis report.
  With `ANTHROPIC_API_KEY` set, the **aggregated capability table only**
  (never raw measurement data) is sent to the Claude API for an enriched
  report, with silent fallback to the rule-based engine.
- **New `picqa.report.dashboard`** — single-file HTML dashboard reusing
  `viz.wafer_map`: quality cards, insight, capability table, wafer maps and
  the full non-PASS flag list.
- **New `picqa wafersense` CLI subcommand** — end-to-end run producing the
  dashboard, `features_quality.csv` and `capability_summary.csv`.
- **New Streamlit GUI (`app.py`)** — thresholds and spec limits editable
  live; XML parsing is cached so re-grading needs no re-parse.
- **Tests** — 13 new cases in `tests/test_wafersense.py`; full suite now
  105 passing.
- Verified on HY202103: 98 MZM records -> 71 PASS / 27 DEAD, with the 27
  dead runs tracing to exactly two measurement sessions (D23
  `20190531_072042`, D24 `20190531_151815`). The same dies pass in a later
  session, confirming a session-level probe-contact failure rather than
  device failure.

## [1.8.3] — README, CI badge fix, robust workflow
- README fully updated to reflect every feature added since v1.2:
  FWHM/Q analysis, EfficiencyScore, sweet spots, multi-axis sweet
  spots, V-λ plot, per-wafer subfolders, layout-agnostic discovery,
  run.py, Jupyter notebook
- README badge URL fixed: now points at `dw7566/picqa` instead of the
  placeholder `USER/picqa` that caused a permanent "CI failing" badge
- Added License, Python version, and Version badges to README
- GitHub Actions CI workflow rewritten with three independent jobs:
  - `import-check`: smoke-tests installation + imports on Python
    3.9 / 3.10 / 3.11 / 3.12 (fast, the gating check)
  - `tests`: full pytest run on Python 3.11
  - `lint`: ruff check with `continue-on-error: true` (informational
    only — no longer blocks the CI signal)
- Workflow now supports `workflow_dispatch` for manual runs from the
  Actions tab
- pip cache enabled to speed up CI by 20–40s per run


## [1.8.2] — Layout-agnostic data discovery
- `parse_directory()` now works on **any folder structure** containing
  XML files, not just the standard HY202103 layout
- New `_derive_session()` helper picks the best session ID:
  1. If the file lives in a `YYYYMMDD_HHMMSS` folder, that folder name
     is used (100% backward compatible with HY202103 conventions)
  2. Otherwise the XML's `CreationDate` is parsed and bucketed into
     1-minute windows (e.g. "20190715_1917"), so dies measured close
     in time group into the same session even from a flat folder
  3. Falls back to parent folder name if both above fail
- 7 new unit tests covering the new logic + a friendlier error in
  `run.py` when the data folder is missing
- README has a new "Folder layout — flexible" section explaining the
  three supported layouts (standard, arbitrary, flat)


## [1.8.1] — run.py and analysis notebook
- New `run.py` at the project root: one command to produce every
  analysis output for a dataset
  - `python run.py` (uses defaults) or `python run.py --data PATH --out PATH`
  - `--quick` mode runs only parse + extract + score (no plots, no
    integrated report) for fast iteration
  - Pretty per-step timing and progress output
- New `picqa_analysis.ipynb` Jupyter notebook with 8 sections
  documenting the full workflow with commentary
  - Defensive IPython import so the notebook can also be executed as
    a plain script (falls back to printing image paths)
  - All 16 code cells verified to run end-to-end without errors
- README updated with both new entry points in the Quickstart section


## [1.8.0] — Multi-axis sweet spot analysis (FWHM/Q + Vπ + Efficiency)
- `find_sweet_spots()` generalised to accept any score column with a
  ``higher_is_better`` flag; backward-compatible with default
  EfficiencyScore behaviour
- New `find_sweet_spots_multi_metric()` runs sweet-spot analysis
  separately for EfficiencyScore, Q-factor, FWHM, and Vπ
- New `find_combined_sweet_spots()` flags positions that are sweet on
  two or more independent quality axes — the most actionable output
  for binning decisions
- New `plot_multi_metric_sweet_spots()` (per-metric grid) and
  `plot_combined_sweet_spots()` (single map showing which axes
  agree on each position)
- DEFAULT_WEIGHTS in EfficiencyScore now includes Q_factor (0.75) so
  spectral selectivity contributes when fwhm CSV is merged
- `picqa report` now auto-merges fwhm_features.csv into the scoring
  input and writes combined_sweet_spots.csv,
  multi_metric_sweet_spots.png, combined_sweet_spots.png
- `picqa efficiency` CLI gains --fwhm flag and prints combined
  sweet spots in the summary

Findings on HY202103:
- Single-axis sweet spots:
  - EfficiencyScore: (0,3), (0,-3), (2,0)
  - Q-factor:        (-3,-3), (2,-3), (-1,-1), (2,2), (-4,0), (-3,2)
  - Vπ:              (3,-1), (0,-3)
- Multi-axis sweet spots (≥ 2 quality axes agree):
  - (0,-3): Eff + Vπ — best for variability AND modulation strength
  - (2,-3): Eff + Q  — robust binning candidate (independent axes)
  - 5 positions strong on FWHM+Q (selectivity-only group; not the
    same dies that score high on overall efficiency)


## [1.7.1] — FWHM wafer map
- New `plot_fwhm_wafermap` in viz/wafer_map.py shows FWHM and Q-factor
  per (Wafer, Band) on side-by-side wafer maps
- Per-band colour scale by default — each (Wafer, Band) panel uses its
  own range so subtle within-wafer variation is visible
- FWHM uses reversed colormap (viridis_r) so smaller (better) FWHM is
  brighter; Q uses standard viridis so larger (better) Q is brighter
- Each cell annotated with its measured value
- New CLI: `picqa plot fwhm_wafermap <fwhm.csv|data-dir> -o map.png`
- Auto-included in `picqa report` and `picqa fwhm` outputs as
  `figures/fwhm_wafermap.png`


## [1.7.0] — FWHM and Q-factor analysis
- New `picqa.analysis.fwhm` module:
  - `fwhm_of_peak()` measures FWHM at -3 dB on a transmission peak or notch
  - Polynomial envelope subtraction (flatten=True) so peaks appear flat near 0 dB
  - Linear interpolation between samples for sub-pm width accuracy
  - `extract_fwhm_features()` builds a die-level table of (centre, FWHM, Q)
- New `picqa.viz.fwhm_plot` module:
  - `plot_fwhm_annotated()` reproduces the textbook FWHM illustration with
    peak line, half-max line, vertical edges, and FWHM arrow + label
  - `plot_q_factor_distribution()` per-wafer box plot + FWHM-vs-Q scatter
- New CLI `picqa fwhm` with --feature, --bias, --drop-db, --no-flatten flags
- Auto-included in `picqa report`: fwhm_features.csv,
  fwhm_annotated.png, q_factor_distribution.png, plus a new
  "FWHM and Q-factor analysis" section
- Q_factor and FWHM_nm added to the EfficiencyScore default direction map
  (Q higher = better, FWHM smaller = better) for use when these columns
  are merged into the scoring DataFrame

Findings on HY202103:
- O-band MZMs (D23, D24, D08-O): median Q ≈ 273, FWHM ≈ 4.8 nm
- C-band MZMs (D07, D08-C):       median Q ≈ 222, FWHM ≈ 7.0 nm
- C-band FWHM is wider because FSR scales as λ²/n_g; Q values are
  consistent across all good wafers (8–25 σ within group)


## [1.6.1] — Cleaner multi-die spectrum plot
- `plot_spectra_grid` rewritten with three display modes:
  - `median_band` (new default): bold median spectrum + 5-95 percentile
    band — clean envelope visualisation, easy to compare across sessions
  - `overlay`: all dies in distinct colours + thick black median curve;
    keeps the original visual but with the median highlighted on top
  - `single`: one representative die per session, picked closest to (0,0);
    the cleanest and easiest visual for direct comparison
- Auto-derives x-axis range from each session's design wavelength so
  O-band and C-band spectra both render correctly
- Now accepts both DCM_LMZO and DCM_LMZC by default; previously
  hard-coded to O-band only
- `picqa report` now generates two spectrum figures: spectra.png
  (median_band) and spectra_single.png (single)
- `picqa plot spectra --spectra-mode {median_band|overlay|single}`
  exposes mode selection via CLI


## [1.6.0] — V-λ plot and per-wafer figure folders
- New `plot_v_lambda` function: dedicated single-panel V-λ graph
  showing voltage vs notch wavelength shift Δλ with linear fit; the
  slope is the wavelength modulation efficiency (nm/V or pm/V)
- Each measured bias point annotated with (V, Δλ) labels
- Modulation efficiency highlighted in a yellow info box
- New `_build_per_wafer_figures` in report module: for each (Wafer, Band)
  group, automatically picks the working die closest to (0, 0) and
  generates its own subfolder under `figures/` with 6 plots each
  (IV, spectra, bias_shift, V-λ, V-φ, 6-panel V-π·L)
- `picqa report` output now includes `figures/D07_C/`, `figures/D08_O/`,
  etc. with the per-wafer reference die plots
- Markdown report's "Per-wafer representative-die figures" section
  documents which die was selected for each wafer


## [1.5.0] — Cross-parameter efficiency analysis
- New `picqa.analysis.efficiency_map` module combines all measured
  parameters into one **EfficiencyScore** per die (0-1)
- Robust 5-95th percentile min-max normalisation per metric, configurable
  weights and directions via `EfficiencyConfig`
- **Sweet-spot detection**: identifies die positions that consistently
  appear in the top tier across multiple wafers (process-favoured locations)
- Position summary by region (center/edge), quadrant (NE/NW/SE/SW), and
  radius bin
- New CLI: `picqa efficiency <features.csv> --phase <phase.csv> -o <dir>`
  with --top-n, --threshold, --min-consistency, --normalise-per-wafer flags
- Two new visualisations: `efficiency_wafermap.png` (per-wafer score map)
  and `sweet_spots.png` (consistency + mean score across wafers)
- Auto-included in `picqa report`: 14 figures + 16 CSVs + 10 sections
- 12 new tests (52 total)
- Findings on HY202103: sweet spots at (0,3), (0,-3), (2,0) — top tier
  on 3 of 4 wafers (75% consistency); SW quadrant is weakest


## [1.4.0] — Detailed V-π·L analysis figure
- New `picqa/viz/vpi_analysis.py` reproduces the six-panel V-φ analysis
  figure used in production silicon photonic characterisation pipelines:
  measured + reference polynomial / normalised / focus-on-peak /
  IV / phase-vs-V / Vπ·L-vs-V
- Notch tracking by wavelength continuity (not depth) so multi-FSR
  spectra don't lose lock when normalisation flattens the envelope
- Sub-pm peak localisation via parabolic fit at every bias
- `plot_bias_shift` now auto-derives plot ranges from the measurement's
  design wavelength so it works for both O- and C-band devices (fixes
  empty bias_shift figure for D07)
- Integrated report's bias_shift target now prefers a die with ≥3 deep
  notches, ensuring the figure is informative
- New CLI: `picqa plot vpi_analysis <data-dir> -o file.png`
- Six-panel figure auto-included in `picqa report` output


## [1.3.1] — Device name in CSVs
- All feature CSVs now include `Device` and `TestSite` columns next to `Die`
  so it's obvious from a spreadsheet which device each row corresponds to
  (e.g. `MZMOTE_LULAB_380_500` for an O-band MZM with 380 µm phase shifter)
- Affects mzm_features.csv, pn_segments.csv, pn_length_fit.csv,
  phase_features.csv, and the photodetector CSV
- 9 new test assertions covering the new columns and ordering


## [1.3.0] — Multi-band support
- Band-agnostic parser auto-detects O / C / E / S / L / U from the XML's
  `WL` design parameter or test-site naming convention (LMZO/LMZC,
  PSLOTE/PSLCTE, MZMOTE/MZMCTE)
- New `picqa.io.bands` module with `band_from_wavelength`, `band_from_name`,
  `band_for_measurement`, `default_wavelength_for_band`
- `Measurement` and `PNMeasurement` gain `design_wavelength_nm` and `band`
  fields; extractors use them instead of a hardcoded 1310 nm
- `parse_directory` now accepts a list of test sites; `MZM_TEST_SITES` and
  `PN_TEST_SITES` constants drive multi-site scans
- Feature tables get `Band` and `DesignWavelength_nm` columns; legacy
  column `PeakIL_near_1310_dB` retained as alias of new `PeakIL_dB`
- 19 new tests for band detection (62 total)
- D07 wafer (C-band only) is now part of every analysis without code changes


## [1.2.0] — Projects 1 + 2
- Wafer-level uniformity analysis (center-vs-edge, radial trends, FSR-to-index, IV uniformity)
- V-phi extraction: Vπ, Vπ·L, ER from existing dλ/dV data
- New CLI: `picqa uniformity`, `picqa phase`
- New plot kinds: radial, center_vs_edge, vphi, vpi
- 14 new tests; integrated into unified report (now 11 figures + 11 CSVs)


All notable changes to this project will be documented in this file.

## [1.0.0] — Initial release

- Full module surface (io, extract, analysis, viz, report, cli)
- MZM feature extraction (FSR, tuning slope, peak IL, leakage)
- Photodetector dark current extraction
- Spec-based yield evaluation from YAML
- Failed-contact heuristic
- Five plot types: IV grid, spectra grid, bias-shift, wafer map, summary
- Markdown report generator
- 6 test modules, end-to-end CLI tests

## [0.5.0] — Reporting

- `report/markdown.py` — full Markdown report assembly
- `picqa report` CLI subcommand

## [0.4.0] — Analysis & visualisation

- `analysis/yield_calc.py` with YAML spec loading
- `analysis/statistics.py` robust grouped statistics
- `analysis/outlier.py` failed-contact heuristic
- All `viz/` plot modules

## [0.3.0] — Multi-device extraction

- `extract/photodetector.py`
- `extract/waveguide.py` (stub)

## [0.2.0] — MZM extraction

- `extract/mzm.py` with FSR / tuning slope / peak IL
- `picqa extract mzm` CLI

## [0.1.0] — Foundations

- `pyproject.toml`, CI workflow, license
- `io/schemas.py` data containers
- `io/xml_parser.py` parser + inventory
- `picqa inventory`, `picqa parse` CLI
