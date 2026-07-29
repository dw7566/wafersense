@echo off
REM ===========================================================================
REM  WaferSense — Windows 실행파일(.exe) 빌드
REM
REM  사용법: 이 파일을 더블클릭하거나, 명령 프롬프트에서 build_exe.bat 실행
REM  결과물: dist\WaferSense.exe  (단일 실행파일, 약 150MB)
REM  소요시간: 2~5분
REM ===========================================================================
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo.
echo ============================================================
echo   WaferSense 실행파일 빌드
echo ============================================================
echo.

REM --- 1. Python 확인 -------------------------------------------------------
python --version >nul 2>&1
if errorlevel 1 (
    echo [오류] Python을 찾을 수 없습니다.
    echo        https://www.python.org/downloads/ 에서 설치하세요.
    echo        설치 시 "Add Python to PATH" 를 반드시 체크하세요.
    pause
    exit /b 1
)
for /f "delims=" %%v in ('python --version') do echo   [1/5] %%v 확인됨

REM --- 2. 의존 패키지 -------------------------------------------------------
echo   [2/5] 의존 패키지 설치 중... (처음 실행 시 몇 분 걸릴 수 있습니다)
python -m pip install --quiet --upgrade pip
python -m pip install --quiet -r requirements.txt
if errorlevel 1 (
    echo [오류] 의존 패키지 설치에 실패했습니다.
    pause
    exit /b 1
)

REM --- 3. picqa 설치 --------------------------------------------------------
echo   [3/5] picqa 패키지 설치 중...
python -m pip install --quiet -e .
if errorlevel 1 (
    echo [오류] picqa 설치에 실패했습니다. 저장소 루트에서 실행했는지 확인하세요.
    pause
    exit /b 1
)

REM --- 4. PyInstaller -------------------------------------------------------
echo   [4/5] PyInstaller 준비 중...
python -m pip install --quiet pyinstaller
if errorlevel 1 (
    echo [오류] PyInstaller 설치에 실패했습니다.
    pause
    exit /b 1
)

REM --- 5. 빌드 --------------------------------------------------------------
echo   [5/5] 실행파일 빌드 중... (2~5분 소요, 창을 닫지 마세요)
echo.
python -m PyInstaller WaferSense.spec --noconfirm --clean
if errorlevel 1 (
    echo.
    echo [오류] 빌드에 실패했습니다. 위 메시지를 확인하세요.
    pause
    exit /b 1
)

echo.
echo ============================================================
if exist "dist\WaferSense.exe" (
    echo   빌드 완료!
    echo.
    echo   실행파일: %CD%\dist\WaferSense.exe
    echo.
    echo   * 샘플 데이터를 함께 쓰려면 data 폴더를
    echo     dist 폴더 안으로 복사하세요.
    echo   * 첫 실행 시 Windows Defender 경고가 뜰 수 있습니다.
    echo     서명되지 않은 실행파일이라 그렇습니다.
    echo     "추가 정보" - "실행" 을 누르면 됩니다.
) else (
    echo   [경고] dist\WaferSense.exe 를 찾을 수 없습니다.
    echo          위 로그에서 오류를 확인하세요.
)
echo ============================================================
echo.
pause
