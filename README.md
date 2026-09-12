# WaferSense

[![Tests](https://img.shields.io/badge/tests-115%20passing-brightgreen.svg)](tests/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.9%2B-blue.svg)](https://www.python.org/downloads/)
[![Version](https://img.shields.io/badge/version-1.9.0-green.svg)](CHANGELOG.md)
[![Docker](https://img.shields.io/badge/docker-compose%20up-2496ED.svg)](Dockerfile)

**웨이퍼 계측 데이터 신뢰성 판별 및 공정능력 자동 분석 시스템**

계측 장비가 생산한 원시 XML 측정 데이터를 넣으면, 무효 측정(dead run)을 자동 판별해
분리하고, 규격 대비 산포(NU/CV/Cpk)로 공정능력을 평가하며, 생성형 AI 기반 자연어
분석 리포트를 생성합니다.

CLI, 데스크톱 GUI(Tkinter), 웹 GUI(Streamlit) 세 가지 방식으로 실행할 수 있고,
데스크톱 GUI는 Windows 실행파일(.exe)로도 빌드됩니다. 웹 GUI와 CLI는 파이썬 설치
없이 Docker 컨테이너로도 실행됩니다.

---

## 왜 만들었나

계측 데이터 분석의 첫 번째 병목은 값을 읽는 일이 아니라, **어떤 측정을 믿을 수
있는지 가려내는 일**입니다. 프로브 접촉 불량이나 장비 오작동으로 생긴 무효 측정이
통계에 섞이면 공정 판단 자체가 오염됩니다. 또한 현장의 지표 관리가 평균과 합격률
중심이어서, 규격 안에 있지만 산포가 확대되는 열화 신호를 놓치는 경우가 많습니다.

WaferSense는 이 두 문제를 각각 **3등급 신뢰성 판별 계층**과 **Cpk 기반 산포
지표 계층**으로 해결합니다.

## 핵심 기능

- **신뢰성 판별** — 모든 측정에 `PASS`/`SUSPECT`/`DEAD` 등급과 사유를 기록합니다.
  데이터를 삭제하지 않으므로 필터링 자체가 감사 가능합니다.
- **공정능력 분석** — 웨이퍼 × 밴드별 NU/CV/Cpk를 규격 한계 대비 산출합니다.
- **다중 LLM 지원** — Anthropic·Gemini·OpenAI·OpenRouter 키를 넣으면 접두사로
  자동 인식하며, 모델이 사용 중단(404)되면 다음 세대로 자동 재시도합니다.
  실패 시 사유를 그대로 보여주고 규칙 기반 리포트로 폴백합니다(조용한 실패 없음).
- **세 가지 실행 방식** — CLI(배치 처리) / 데스크톱 GUI(파일 임포트 → 분석 →
  결과 확인) / 웹 GUI(Streamlit)
- **검증 도구** — 정답을 아는 합성 데이터 생성기로 판별 로직을 직접 검증할 수
  있습니다.

## 빠른 시작

두 가지 방법이 있습니다. 처음 실행해 본다면 **A(Docker)** 쪽이 훨씬 빠릅니다.

### A. Docker — 명령 한 줄

```bash
docker compose up --build
```

브라우저에서 `http://localhost:8501`을 열면 웹 GUI가 뜹니다.

**이게 무슨 일을 하는 건가요?** PC방을 떠올리면 쉽습니다. PC방은 어느 자리에 앉아도
환경이 똑같고, 재부팅하면 원래 상태로 돌아옵니다. 관리자가 만들어 둔 **원본 디스크
이미지**를 매번 그대로 찍어내기 때문입니다.

Docker 이미지가 바로 그 원본 디스크입니다. 파이썬 3.11, numpy, matplotlib, 한글
폰트까지 전부 그 안에 들어 있어서 **여러분 PC에는 아무것도 설치하지 않습니다.**
파이썬이 몇 버전이든, 다른 프로젝트가 numpy 몇 버전을 쓰고 있든 결과가 같고, 다 쓴
뒤에는 `docker rmi wafersense:1.9.0` 한 번으로 흔적 없이 사라집니다.

다만 PC방에서 저장할 파일을 USB로 빼두듯, 계측 데이터와 분석 결과는 컨테이너 바깥에
둡니다. `compose.yaml`이 이 연결을 이미 잡아 둡니다.

| 내 PC의 폴더 | 컨테이너 안의 경로 | 용도 |
|---|---|---|
| `./data` | `/app/data` (읽기 전용) | 계측 원본 XML |
| `./output` | `/app/output` | 리포트·웨이퍼맵 산출물 |

CLI 배치 분석도 같은 이미지로 실행됩니다.

```bash
docker compose run --rm wafersense picqa wafersense data/HY202103 -o output/run1
```

AI 리포트를 쓰려면 프로젝트 루트에 `.env` 파일을 만들고 키를 넣으세요. `.gitignore`에
등록돼 있어 커밋되지 않고, 이미지에도 굽지 않습니다. 비워 두면 규칙 기반 리포트로
동작합니다.

```
ANTHROPIC_API_KEY=sk-...
```

> **데스크톱 GUI와 `.exe`는 컨테이너에 담기지 않습니다.** Tkinter는 화면(디스플레이
> 서버)이 필요하고 `.exe`는 Windows 전용이라, 컨테이너로 옮길 수 있는 것은 웹 GUI와
> CLI뿐입니다. 데스크톱 쪽은 아래 B 방법을 쓰세요.

### B. 직접 설치

```bash
git clone https://github.com/dw7566/wafersense.git
cd wafersense
pip install -r requirements.txt
pip install -e .

python wafersense_app.py          # 데스크톱 GUI
# 또는
picqa wafersense data/HY202103 -o output   # CLI
# 또는
streamlit run app.py              # 웹 GUI
```

Windows에서는 `WaferSense_실행.bat`(빌드 없이 실행) 또는 `build_exe.bat`
(실행파일 빌드)를 더블클릭하면 됩니다. 자세한 내용은 [`시작하기.md`](시작하기.md)를
참고하세요.

## 검증 결과

동봉된 합성 데이터(`data/SYNTH01`, 정답을 알고 생성)로 검증한 결과입니다.

| 웨이퍼 | 주입한 상태 | 판정 결과 |
|---|---|---|
| W01, W02 | 정상 | 전건 PASS |
| W03 | 변조 효율 열화 (공정 이상) | PASS이나 Cpk 0.28로 자동 지목 |
| W04 | 프로브 접촉 실패 (장비 문제) | 해당 세션 12건 DEAD (오탐 0, 미탐 0) |

**장비 문제와 공정 이상을 구분해 낸다**는 것이 이 시스템의 핵심 검증 포인트입니다.
자세한 내용은 [`docs/WaferSense_사용가이드.pdf`](docs/WaferSense_사용가이드.pdf)와
[`CHANGELOG.md`](CHANGELOG.md)를 참고하세요.

## 아키텍처

```
[1] Parse      원시 계측 XML → 구조화된 측정 데이터
[2] Extract    파장 스윕 → FSR·튜닝 슬로프·Peak IL 등 특징 추출
[3] Quality    3등급 신뢰성 판별 (PASS/SUSPECT/DEAD + 사유)
[4] Capability 웨이퍼×밴드별 NU/CV/Cpk 산출
[5] Report     자연어 리포트(LLM/규칙 기반) + 웨이퍼맵 + HTML 대시보드
```

```
src/picqa/
├── io/            XML 파싱, 스키마 정의
├── extract/       MZM 광학·전기 특징 추출
├── analysis/       웨이퍼 균일도, 이상치, 공정능력(capability.py)
├── quality/        신뢰성 판별 계층 (dead-run detection)
├── report/         자연어 리포트(insight.py), 다중 LLM(llm_client.py),
│                    HTML 대시보드(dashboard.py)
└── viz/            웨이퍼맵, 스펙트럼 플로팅

wafersense_app.py   데스크톱 GUI (Tkinter)
app.py               웹 GUI (Streamlit)
tools/               합성 데이터 생성기

Dockerfile           웹 GUI + CLI 컨테이너 이미지 정의
compose.yaml         포트·데이터 볼륨을 연결해 실행
.dockerignore        122MB의 data/를 빌드 컨텍스트에서 제외
```

## 프로젝트 계보

WaferSense의 계측 데이터 파싱·특징 추출·시각화 엔진은 [picqa](https://github.com/dw7566/picqa)
(동일 저자가 개발한 실리콘 포토닉스 분석 라이브러리, MIT 라이선스)를 기반으로
합니다. 신뢰성 판별 계층(`quality/`), 공정능력 분석(`analysis/capability.py`),
다중 LLM 리포트(`report/insight.py`, `report/llm_client.py`), 데스크톱·웹 GUI는
이 프로젝트에서 새로 개발되었습니다. picqa 자체 문서는
[`docs/PICQA_LIBRARY.md`](docs/PICQA_LIBRARY.md)에 보존되어 있습니다.

## 라이선스

MIT — [`LICENSE`](LICENSE) 참고.

## 테스트

```bash
python -m pytest tests/ -q
# → 115 passed
```
