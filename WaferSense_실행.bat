@echo off
REM ===========================================================================
REM  WaferSense 실행 (빌드 없이 바로 사용)
REM
REM  exe 빌드가 부담스러우면 이 파일을 더블클릭하세요.
REM  Python이 설치되어 있으면 곧바로 GUI가 뜹니다.
REM ===========================================================================
chcp 65001 >nul
setlocal
cd /d "%~dp0"

python --version >nul 2>&1
if errorlevel 1 (
    echo [오류] Python을 찾을 수 없습니다.
    echo        https://www.python.org/downloads/ 에서 설치하세요.
    echo        설치 시 "Add Python to PATH" 를 반드시 체크하세요.
    pause
    exit /b 1
)

REM picqa가 설치되어 있는지 확인하고, 없으면 설치
python -c "import picqa" >nul 2>&1
if errorlevel 1 (
    echo 최초 실행 준비 중입니다... 잠시만 기다려 주세요.
    python -m pip install --quiet -r requirements.txt
    python -m pip install --quiet -e .
)

start "" pythonw wafersense_app.py
exit /b 0
