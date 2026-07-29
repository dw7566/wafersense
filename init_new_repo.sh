#!/usr/bin/env bash
# ===========================================================================
# WaferSense — 새 독립 GitHub 저장소 생성 및 최초 푸시
#
# picqa 저장소에 추가하는 것이 아니라, WaferSense 단독 저장소를 새로 만든다.
# 이 폴더(WaferSense/)가 이미 picqa 코드 전체 + WaferSense 확장 +
# 샘플 데이터를 포함한 완전한 독립 프로젝트다.
#
# 사용법:
#   1) GitHub에서 먼저 빈 저장소를 만든다 (README/License 체크 해제)
#      https://github.com/new  ->  Repository name: wafersense
#   2) 이 스크립트를 WaferSense 폴더 안에서 실행:
#        bash init_new_repo.sh https://github.com/사용자명/wafersense.git
# ===========================================================================
set -euo pipefail

REMOTE_URL="${1:-}"
BRANCH="${2:-main}"

if [ -z "$REMOTE_URL" ]; then
  echo "사용법: bash init_new_repo.sh <원격저장소_URL> [브랜치명]" >&2
  echo "예:     bash init_new_repo.sh https://github.com/dw7566/wafersense.git" >&2
  exit 1
fi

echo "=== 1. 폴더 확인 ==="
if [ ! -f "wafersense_app.py" ] || [ ! -d "src/picqa" ]; then
  echo "오류: WaferSense 폴더 루트에서 실행하세요 (wafersense_app.py 가 보여야 함)." >&2
  exit 1
fi
echo "  OK"

echo "=== 2. git 사용자 정보 확인 ==="
if ! git config user.name >/dev/null 2>&1 || ! git config user.email >/dev/null 2>&1; then
  echo "오류: git 사용자 정보가 없습니다. 먼저 실행하세요:" >&2
  echo '  git config --global user.name "이름"' >&2
  echo '  git config --global user.email "메일주소"' >&2
  exit 1
fi
echo "  OK — $(git config user.name) <$(git config user.email)>"

echo "=== 3. 불필요한 산출물 정리 ==="
find . -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true
rm -rf .pytest_cache src/*.egg-info output res build dist 2>/dev/null || true
cat > .gitignore <<'GITIGNORE'
__pycache__/
*.pyc
*.egg-info/
.pytest_cache/
output/
res/
build/
dist/
*.spec.bak
GITIGNORE
echo "  OK"

echo "=== 4. 테스트 ==="
python -m pytest tests/ -q || { echo "테스트 실패 — 초기화를 중단합니다." >&2; exit 1; }

echo "=== 5. Git 저장소 초기화 ==="
if [ -d ".git" ]; then
  echo "  이미 git 저장소입니다. 기존 이력을 유지합니다."
else
  git init -q
  git branch -M "$BRANCH"
  echo "  OK — 새 저장소 초기화 ($BRANCH 브랜치)"
fi

echo "=== 6. 커밋 ==="
git add -A
if git diff --cached --quiet; then
  echo "  변경사항이 없습니다. (이미 커밋된 상태일 수 있습니다)"
else
  git commit -q -m "Initial commit: WaferSense v1.9.0

웨이퍼 계측 데이터 신뢰성 판별 및 공정능력 자동 분석 시스템.

- picqa.quality: 3등급 dead-run 판별 (PASS/SUSPECT/DEAD, 사유 기록)
- picqa.analysis.capability: 웨이퍼x밴드별 NU/CV/Cpk
- picqa.report.insight/llm_client: 다중 LLM 자연어 리포트
  (Anthropic/Gemini/OpenAI/OpenRouter 자동 인식, 모델 폴백, 실패 사유 노출)
- picqa.report.dashboard: 단일 HTML 대시보드
- wafersense_app.py: 데스크톱 GUI (Tkinter, 4단계 워크플로우)
- app.py: 웹 GUI (Streamlit)
- tools/make_synthetic_data.py: 검증용 합성 데이터 생성기
- 테스트 115종, 실측(HY202103) + 합성(SYNTH01) 데이터 포함

picqa(github.com/dw7566/picqa)의 파싱·추출·시각화 엔진을 기반으로 함."
  echo "  OK — 커밋 생성됨"
fi

echo "=== 7. 원격 저장소 연결 ==="
if git remote get-url origin >/dev/null 2>&1; then
  git remote set-url origin "$REMOTE_URL"
else
  git remote add origin "$REMOTE_URL"
fi
echo "  origin -> $REMOTE_URL"

echo "=== 8. 푸시 ==="
git log --oneline -1
echo
read -r -p "'$REMOTE_URL' 로 푸시할까요? [y/N] " ans
if [ "$ans" = "y" ]; then
  git push -u origin "$BRANCH"
  echo
  echo "완료! 저장소를 확인하세요:"
  echo "  ${REMOTE_URL%.git}"
else
  echo "커밋만 완료했습니다. 나중에 푸시하려면:"
  echo "  git push -u origin $BRANCH"
fi
