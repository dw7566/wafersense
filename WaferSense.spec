# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 스펙 — WaferSense 데스크톱 실행파일 빌드.

Windows:  pyinstaller WaferSense.spec      →  dist/WaferSense.exe
macOS/Linux 도 동일 명령으로 각 플랫폼 실행파일이 생성된다.

주의: PyInstaller는 크로스 컴파일을 지원하지 않는다.
      Windows용 .exe는 반드시 Windows에서 빌드해야 한다.
"""
from PyInstaller.utils.hooks import collect_submodules, collect_data_files

hidden = []
# picqa 전체 서브모듈 (동적 import 대비)
hidden += collect_submodules("picqa")
# 과학 스택에서 PyInstaller가 놓치기 쉬운 항목들
hidden += [
    "scipy._lib.array_api_compat.numpy.fft",
    "scipy.special._cdflib",
    "scipy.optimize._minpack2",
    "scipy.interpolate._pchip",
    "matplotlib.backends.backend_agg",
    "pandas._libs.tslibs.base",
]

datas = []
datas += collect_data_files("matplotlib", subdir="mpl-data")

a = Analysis(
    ["wafersense_app.py"],
    pathex=["src"],
    binaries=[],
    datas=datas,
    hiddenimports=hidden,
    hookspath=[],
    runtime_hooks=[],
    # 용량 절감: GUI에 불필요한 대형 패키지 제외
    excludes=[
        "streamlit", "pytest", "IPython", "jupyter", "notebook",
        "PyQt5", "PyQt6", "PySide2", "PySide6", "wx",
        "matplotlib.backends.backend_qt5agg",
        "matplotlib.backends.backend_webagg",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="WaferSense",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,          # 콘솔 창 없이 GUI만 표시
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,              # 아이콘이 있으면 "icon.ico" 로 지정
)
