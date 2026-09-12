# syntax=docker/dockerfile:1
#
# WaferSense — 웹 GUI(Streamlit) + CLI(picqa) 실행 이미지.
#
#   docker compose up --build      # 웹 GUI  → http://localhost:8501
#   docker compose run --rm wafersense picqa wafersense data/HY202103 -o output/run1
#
# 데스크톱 GUI(wafersense_app.py)는 디스플레이 서버가 필요하므로 포함하지 않는다.

FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MPLBACKEND=Agg \
    MPLCONFIGDIR=/tmp/matplotlib \
    STREAMLIT_SERVER_HEADLESS=true \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false

# 한글 폰트. src/picqa/viz/labels.py의 configure_korean_font()가 리눅스에서
# NanumGothic을 후보로 찾는다. 이게 없으면 웨이퍼맵 한글 라벨이 □□□로 나온다.
RUN apt-get update \
 && apt-get install -y --no-install-recommends fonts-nanum \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# [1] 의존성 레이어 — src/를 고쳐도 이 레이어는 캐시에서 재사용된다.
#     numpy/scipy/matplotlib/scikit-learn 재설치를 피하는 것이 목적.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# [2] 패키지 레이어 — picqa 콘솔 스크립트를 등록한다.
#     pyproject.toml의 readme = "README.md" 때문에 README.md도 있어야 빌드된다.
#     의존성은 [1]에서 핀 버전으로 이미 설치했으므로 --no-deps.
COPY pyproject.toml README.md ./
COPY src/ ./src/
RUN pip install --no-cache-dir --no-deps .

# [3] 앱 레이어
COPY app.py ./
COPY configs/ ./configs/

RUN useradd -m -u 1000 app \
 && mkdir -p /app/output \
 && chown -R app:app /app
USER app

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health')"

CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501"]
