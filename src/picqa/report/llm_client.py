"""다중 LLM 제공자 지원 — API 키만 넣으면 제공자를 자동 판별한다.

지원 방식
---------
1. **접두사 자동 판별** — 키 형식으로 제공자를 알아낸다.

   ==================  ==========================================
   키 접두사            제공자
   ==================  ==========================================
   ``sk-ant-``         Anthropic (Claude)
   ``AIza``            Google (Gemini)
   ``sk-or-``          OpenRouter (수백 개 모델 게이트웨이)
   ``sk-proj-`` / ``sk-``  OpenAI
   ==================  ==========================================

2. **OpenAI 호환 폴백** — 위 어디에도 안 걸리면 OpenAI 호환 규격
   (``/v1/chat/completions``)으로 시도한다. 대부분의 상용·로컬 LLM
   서비스가 이 규격을 따르므로 실질적으로 대다수를 커버한다.
   ``base_url`` 을 넘기면 임의의 엔드포인트도 사용할 수 있다.

설계 원칙
---------
* 실패를 숨기지 않는다. 어떤 제공자로 시도했고 왜 실패했는지 그대로 반환한다.
* 제공자별 요청/응답 형식 차이는 이 모듈 안에서만 처리한다.
  호출부는 ``call_llm(prompt, api_key)`` 하나만 알면 된다.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass

TIMEOUT = 120
# Gemini 3.x 등 thinking이 기본 활성인 모델은 사고 토큰이 출력 예산을
# 함께 소모한다. 넉넉히 잡지 않으면 본문이 중간에 잘린다.
MAX_OUTPUT_TOKENS = 8000


@dataclass(frozen=True)
class Provider:
    """제공자 정의."""
    key: str            # 내부 식별자
    name: str           # 화면 표시명
    default_model: str
    url: str
    style: str          # "anthropic" | "gemini" | "openai"


# 모델이 사용 중단되어 404가 뜨면 이 순서로 자동 재시도한다.
# 별칭(가장 안정적) -> 최신 세대 -> 이전 세대 순.
MODEL_FALLBACKS: dict[str, list[str]] = {
    "gemini": ["gemini-flash-latest", "gemini-3.5-flash", "gemini-3.6-flash",
              "gemini-2.5-flash", "gemini-2.5-flash-lite"],
    "anthropic": ["claude-sonnet-5", "claude-sonnet-4-6"],
    "openai": ["gpt-4o-mini", "gpt-4o"],
    "openrouter": ["anthropic/claude-sonnet-4.5", "openai/gpt-4o-mini"],
}

PROVIDERS: dict[str, Provider] = {
    "anthropic": Provider(
        key="anthropic", name="Anthropic (Claude)",
        default_model="claude-sonnet-5",
        url="https://api.anthropic.com/v1/messages",
        style="anthropic"),
    "gemini": Provider(
        key="gemini", name="Google (Gemini)",
        default_model="gemini-flash-latest",
        url="https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        style="gemini"),
    "openai": Provider(
        key="openai", name="OpenAI",
        default_model="gpt-4o-mini",
        url="https://api.openai.com/v1/chat/completions",
        style="openai"),
    "openrouter": Provider(
        key="openrouter", name="OpenRouter",
        default_model="anthropic/claude-sonnet-4.5",
        url="https://openrouter.ai/api/v1/chat/completions",
        style="openai"),
    "compatible": Provider(
        key="compatible", name="OpenAI 호환 (자동 시도)",
        default_model="gpt-3.5-turbo",
        url="https://api.openai.com/v1/chat/completions",
        style="openai"),
}


def detect_provider(api_key: str) -> Provider:
    """키 접두사로 제공자를 판별한다. 실패하면 OpenAI 호환으로 폴백.

    Gemini 키 형식 참고: Google은 2026년 6월부터 API 키를 기존 "Standard"
    (``AIza...``) 에서 "Auth" 키(``AQ.Ab...``) 로 전환 중이다. AI Studio에서
    새로 발급하는 키는 이제 기본적으로 AQ. 형식이며, Standard 키는
    2026년 9월부로 전면 중단 예정이다. 두 형식 모두 Gemini로 인식한다.
    """
    k = (api_key or "").strip()
    if k.startswith("sk-ant-"):
        return PROVIDERS["anthropic"]
    if k.startswith("AIza") or k.startswith("AQ."):
        return PROVIDERS["gemini"]
    if k.startswith("sk-or-"):
        return PROVIDERS["openrouter"]
    if k.startswith(("sk-proj-", "sk-")):
        return PROVIDERS["openai"]
    return PROVIDERS["compatible"]


# ------------------------------------------------------------ 제공자별 어댑터
def _build_request(provider: Provider, prompt: str, api_key: str, model: str,
                   base_url: str | None) -> urllib.request.Request:
    if provider.style == "anthropic":
        url = base_url or provider.url
        body = {"model": model, "max_tokens": MAX_OUTPUT_TOKENS,
                "messages": [{"role": "user", "content": prompt}]}
        headers = {"content-type": "application/json", "x-api-key": api_key,
                   "anthropic-version": "2023-06-01"}
    elif provider.style == "gemini":
        url = (base_url or provider.url).format(model=model)
        url = f"{url}?key={api_key}"
        body = {"contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"maxOutputTokens": MAX_OUTPUT_TOKENS}}
        headers = {"content-type": "application/json"}
    else:  # openai 호환
        url = base_url or provider.url
        body = {"model": model, "max_tokens": MAX_OUTPUT_TOKENS,
                "messages": [{"role": "user", "content": prompt}]}
        headers = {"content-type": "application/json",
                   "authorization": f"Bearer {api_key}"}
    return urllib.request.Request(url, data=json.dumps(body).encode(),
                                  headers=headers)


def _extract_text(provider: Provider, data: dict) -> str:
    if provider.style == "anthropic":
        return "".join(b.get("text", "") for b in data.get("content", []))
    if provider.style == "gemini":
        parts = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
        # thought=True 파트는 모델의 사고 과정이므로 리포트 본문에서 제외한다.
        return "".join(p.get("text", "") for p in parts if not p.get("thought"))
    choices = data.get("choices") or [{}]
    return choices[0].get("message", {}).get("content", "") or ""


def _error_detail(provider: Provider, exc: urllib.error.HTTPError) -> str:
    try:
        payload = json.loads(exc.read())
    except Exception:  # noqa: BLE001
        return ""
    err = payload.get("error")
    if isinstance(err, dict):
        return str(err.get("message", ""))[:200]
    if isinstance(err, str):
        return err[:200]
    return ""


def _hint(code: int, provider: Provider, model: str) -> str:
    if code == 401 or code == 403:
        return f" ({provider.name} API 키를 확인하세요)"
    if code == 404:
        return f" (모델 '{model}' 을 사용할 수 없습니다)"
    if code == 429:
        return " (요청 한도를 초과했습니다. 잠시 후 재시도하세요)"
    if code == 400:
        return " (요청 형식 또는 크레딧 잔액을 확인하세요)"
    return ""


# ----------------------------------------------------------------- 공개 API
def call_llm(prompt: str, api_key: str, *, model: str | None = None,
             provider_key: str | None = None,
             base_url: str | None = None) -> tuple[str | None, str]:
    """LLM을 호출한다. 반환값은 ``(응답텍스트 | None, 상태문자열)``.

    성공 시 상태는 ``"llm:<제공자명>/<모델>"``,
    실패 시 ``"llm-failed: ..."`` 형태로 사유를 담는다.
    """
    key = (api_key or "").strip()
    if not key:
        return None, "rule"

    provider = PROVIDERS.get(provider_key or "", None) or detect_provider(key)

    # 시도할 모델 후보: 사용자가 명시했으면 그것만, 아니면 폴백 목록 전체
    if model:
        candidates = [model]
    else:
        candidates = MODEL_FALLBACKS.get(provider.key, [provider.default_model])

    last_error = ""
    for candidate in candidates:
        try:
            req = _build_request(provider, prompt, key, candidate, base_url)
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                data = json.loads(resp.read())
            text = _extract_text(provider, data)
            if not text.strip():
                last_error = f"llm-failed: {provider.name} 응답이 비어 있습니다"
                continue
            return text, f"llm:{provider.name}/{candidate}"
        except urllib.error.HTTPError as exc:
            detail = _error_detail(provider, exc)
            last_error = (f"llm-failed: {provider.name} HTTP {exc.code}"
                         f"{_hint(exc.code, provider, candidate)} {detail}").strip()
            if exc.code == 404:
                continue  # 다음 후보 모델로 재시도
            break  # 401/403/429 등은 모델을 바꿔봐야 소용없으므로 즉시 중단
        except urllib.error.URLError as exc:
            return None, f"llm-failed: 네트워크 오류 — {exc.reason}"
        except Exception as exc:  # noqa: BLE001
            return None, f"llm-failed: {type(exc).__name__} — {exc}"

    return None, last_error or f"llm-failed: {provider.name} 사용 가능한 모델을 찾지 못했습니다"
