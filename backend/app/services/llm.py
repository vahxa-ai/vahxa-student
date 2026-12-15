"""
Model routing for every AI feature.

Admins choose the active model on the Admin page (stored in the app_settings table):
  * Gemma 4 on Vertex AI (OpenAI-compatible Chat Completions; the original default)
  * Claude on Vertex AI (same Google Cloud project and credentials; needs Claude quota in the project)
  * Claude through the Anthropic API (needs ANTHROPIC_API_KEY)

`complete()` is the single entry point; it raises RuntimeError with a readable message on failure,
which every AI route maps to a clean 502.
"""
import asyncio
import logging
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

import anthropic
import httpx
from sqlalchemy import select

from app.core.config import settings
from app.services import gcp

logger = logging.getLogger(__name__)

GEMMA = "gemma"            # Vertex AI OpenAI-compatible endpoint
GEMMA_ID = "gemma"         # the default model when nothing (or nothing usable) is configured
CLAUDE_VERTEX = "claude-vertex"
CLAUDE_API = "claude-api"

EFFORTS = ("low", "medium", "high")
DEFAULT_EFFORT = "medium"


@dataclass(frozen=True)
class ModelOption:
    id: str
    label: str
    provider: str
    model: str
    description: str
    # Server-side refusal fallback (Claude API) or client-side fallback models (Vertex)
    fallbacks: tuple[str, ...] = ()


def _catalog() -> list[ModelOption]:
    claude = [
        ("claude-opus-5-5", "Claude Opus 5.5", "Most capable Claude model: best for curricula, exams and labs.",
         ("claude-opus-4-8",)),
        ("claude-sonnet-5-5", "Claude Sonnet 5.5", "Fast and strong: a good balance of quality and cost.",
         ("claude-sonnet-5",)),
        ("claude-haiku-5-5", "Claude Haiku 5.5", "Fastest and cheapest Claude model.", ()),
    ]
    options = [ModelOption("gemma", "Gemma 4 (Vertex AI)", GEMMA, settings.vertex_model,
                           "Google's open model, served from your Google Cloud project.")]
    for model, label, desc, fb in claude:
        options.append(ModelOption(f"vertex:{model}", f"{label} (Vertex AI)", CLAUDE_VERTEX, model,
                                   desc + " Billed through Google Cloud.", fb))
    for model, label, desc, fb in claude:
        options.append(ModelOption(f"anthropic:{model}", f"{label} (Anthropic API)", CLAUDE_API, model,
                                   desc + " Billed through your Anthropic account.", fb))
    return options


def options() -> list[ModelOption]:
    return _catalog()


def option(model_id: str) -> Optional[ModelOption]:
    return next((o for o in _catalog() if o.id == model_id), None)


def unavailable_reason(opt: ModelOption) -> Optional[str]:
    """Why this option cannot be used right now (missing credentials), or None."""
    if opt.provider in (GEMMA, CLAUDE_VERTEX) and not gcp.load():
        return "Google Cloud credentials are not configured."
    if opt.provider == CLAUDE_API and not settings.anthropic_api_key:
        return "Set ANTHROPIC_API_KEY on the server to use the Anthropic API."
    return None


# ─── Active choice (stored in the database, cached briefly per instance) ──────────────────────

SETTING_MODEL = "ai_model"
SETTING_EFFORT = "ai_effort"
_CACHE_SECONDS = 30


@dataclass
class ActiveChoice:
    option: ModelOption
    effort: str
    updated_at: Optional[datetime] = None
    updated_by: Optional[str] = None


_cache: Optional[tuple[float, ActiveChoice]] = None


def _gemma_option() -> ModelOption:
    return option(GEMMA_ID)


def _default_choice() -> ActiveChoice:
    """DEFAULT_AI_MODEL if it names a usable model, else Gemma."""
    opt = option(settings.default_ai_model) if settings.default_ai_model else None
    if opt is None or unavailable_reason(opt):
        if settings.default_ai_model and settings.default_ai_model != GEMMA_ID:
            logger.warning("DEFAULT_AI_MODEL=%r is unknown or not configured; using Gemma", settings.default_ai_model)
        opt = _gemma_option()
    return ActiveChoice(opt, DEFAULT_EFFORT)


async def _load_choice() -> ActiveChoice:
    from app.db.database import AsyncSessionLocal
    from app.models.models import AppSetting

    choice = _default_choice()
    async with AsyncSessionLocal() as db:
        rows = {r.key: r for r in (await db.execute(
            select(AppSetting).where(AppSetting.key.in_([SETTING_MODEL, SETTING_EFFORT]))
        )).scalars()}
    model_row, effort_row = rows.get(SETTING_MODEL), rows.get(SETTING_EFFORT)
    if model_row and option(model_row.value):
        saved = option(model_row.value)
        reason = unavailable_reason(saved)
        if reason:   # e.g. the Anthropic API key was removed: keep the app working on Gemma
            logger.warning("Saved AI model %s is not usable (%s); using Gemma", saved.id, reason)
            choice.option = _gemma_option()
        else:
            choice.option = saved
        choice.updated_at, choice.updated_by = model_row.updated_at, model_row.updated_by
    if effort_row and effort_row.value in EFFORTS:
        choice.effort = effort_row.value
    return choice


async def active() -> ActiveChoice:
    global _cache
    now = time.monotonic()
    if _cache and now - _cache[0] < _CACHE_SECONDS:
        return _cache[1]
    try:
        choice = await _load_choice()
    except Exception as e:                       # e.g. table not created yet: fall back to the default
        logger.warning("Could not read the AI model setting: %s", e)
        choice = _cache[1] if _cache else _default_choice()
    _cache = (now, choice)
    return choice


def active_model_name() -> str:
    """Best-effort, synchronous name of the active model (for metadata such as the curriculum library)."""
    return (_cache[1] if _cache else _default_choice()).option.model


async def set_active(model_id: str, effort: str, admin_email: Optional[str]) -> ActiveChoice:
    from app.db.database import AsyncSessionLocal
    from app.models.models import AppSetting

    global _cache
    async with AsyncSessionLocal() as db:
        for key, value in ((SETTING_MODEL, model_id), (SETTING_EFFORT, effort)):
            row = await db.get(AppSetting, key)
            if row is None:
                row = AppSetting(key=key)
                db.add(row)
            row.value, row.updated_at, row.updated_by = value, datetime.utcnow(), admin_email
        await db.commit()
    _cache = None
    return await active()


def configured() -> bool:
    """True if at least one provider has credentials (the precise check happens per call)."""
    return gcp.load() or bool(settings.anthropic_api_key)


# ─── Calls ────────────────────────────────────────────────────────────────────────────────────

SYSTEM_PROMPT = ("You are a helpful student planning assistant. "
                 "Generate well-organized, practical output using markdown.")


async def complete(prompt: str, max_tokens: int = 2048, *, choice: Optional[ActiveChoice] = None) -> str:
    choice = choice or await active()
    opt = choice.option
    reason = unavailable_reason(opt)
    if reason:
        from app.services.ai_service import AIUnavailableError
        raise AIUnavailableError(f"{opt.label} is not available: {reason}")
    if opt.provider == GEMMA:
        return await _gemma(opt.model, prompt, max_tokens)
    return await _claude(opt, choice.effort, prompt, max_tokens)


_GEMMA_ATTEMPTS = 3
_GEMMA_BACKOFF_SECONDS = 2
_RETRYABLE_STATUS = {429, 500, 502, 503, 504}


def _chat_completions_url() -> str:
    loc = settings.vertex_location
    host = "aiplatform.googleapis.com" if loc == "global" else f"{loc}-aiplatform.googleapis.com"
    return f"https://{host}/v1/projects/{gcp.project_id()}/locations/{loc}/endpoints/openapi/chat/completions"


async def _gemma(model: str, prompt: str, max_tokens: int) -> str:
    """Gemma 4 on Vertex AI through its OpenAI-compatible Chat Completions endpoint."""
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}],
        "temperature": 0.7,
        "max_tokens": max_tokens,
    }
    last_error = ""
    for attempt in range(_GEMMA_ATTEMPTS):
        if attempt:
            await asyncio.sleep(_GEMMA_BACKOFF_SECONDS * attempt)
        headers = {"Authorization": f"Bearer {await gcp.access_token()}"}
        try:
            async with httpx.AsyncClient(timeout=180) as client:
                response = await client.post(_chat_completions_url(), json=payload, headers=headers)
        except httpx.TransportError as e:            # dropped connection, timeout, DNS…: retry
            last_error = f"{type(e).__name__}: {e}"
            continue
        if response.status_code in _RETRYABLE_STATUS:  # rate limited / temporarily unavailable: retry
            last_error = f"HTTP {response.status_code}"
            continue
        if response.is_error:
            raise RuntimeError(f"Vertex AI request failed ({response.status_code}): {response.text[:500]}")
        choice = response.json()["choices"][0]
        if choice.get("finish_reason") == "length":
            logger.warning("%s hit max_tokens (%s) — output is truncated", model, max_tokens)
        return choice["message"]["content"]
    raise RuntimeError(f"The AI service is temporarily unavailable — please try again. ({last_error})")


# Claude thinks before answering (adaptive thinking, always on for these models), and thinking
# tokens count against max_tokens, so give each call room on top of the answer budget.
_THINKING_HEADROOM = 16000
_CLAUDE_MAX_TOKENS = 64000
_CLAUDE_TIMEOUT_SECONDS = 600

_clients: dict[str, object] = {}


def _claude_client(opt: ModelOption):
    if opt.provider == CLAUDE_API:
        if CLAUDE_API not in _clients:
            _clients[CLAUDE_API] = anthropic.AsyncAnthropic(
                api_key=settings.anthropic_api_key, timeout=_CLAUDE_TIMEOUT_SECONDS)
        return _clients[CLAUDE_API]
    # Vertex: refusals are retried on an earlier model by the SDK middleware (no server-side fallbacks there)
    key = f"{CLAUDE_VERTEX}:{opt.model}"
    if key not in _clients:
        middleware = ([anthropic.BetaRefusalFallbackMiddleware([{"model": m} for m in opt.fallbacks])]
                      if opt.fallbacks else None)
        _clients[key] = anthropic.AsyncAnthropicVertex(
            project_id=gcp.project_id(), region=settings.claude_vertex_region,
            credentials=gcp.credentials(), timeout=_CLAUDE_TIMEOUT_SECONDS, middleware=middleware)
    return _clients[key]


async def _claude(opt: ModelOption, effort: str, prompt: str, max_tokens: int) -> str:
    client = _claude_client(opt)
    kwargs = dict(
        model=opt.model,
        max_tokens=min(_CLAUDE_MAX_TOKENS, max_tokens + _THINKING_HEADROOM),
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": prompt}],
        output_config={"effort": effort},
    )
    if opt.provider == CLAUDE_API and opt.fallbacks:
        # On a safety decline, the API re-runs the request on a fallback model inside the same call
        kwargs.update(betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    try:
        async with client.beta.messages.stream(**kwargs) as stream:
            message = await stream.get_final_message()
    except anthropic.RateLimitError as e:
        raise RuntimeError(f"{opt.label} is rate limited or out of quota — please try again later. "
                           f"({str(e.message)[:200]})") from e
    except anthropic.AuthenticationError as e:
        raise RuntimeError(f"{opt.label}: the server's credentials were rejected.") from e
    except (anthropic.PermissionDeniedError, anthropic.NotFoundError) as e:
        raise RuntimeError(f"{opt.label} is not enabled for this account or project. "
                           f"({str(e.message)[:200]})") from e
    except anthropic.APIStatusError as e:
        raise RuntimeError(f"{opt.label} request failed ({e.status_code}): {str(e.message)[:300]}") from e
    except anthropic.APIConnectionError as e:
        raise RuntimeError(f"The AI service is temporarily unavailable — please try again. ({e})") from e

    if message.stop_reason == "refusal":
        category = message.stop_details.category if message.stop_details else None
        logger.warning("%s declined a request (category=%s, request_id=%s)", opt.model, category,
                       getattr(message, "_request_id", None))
        raise RuntimeError("The AI model declined this request. Please rephrase it or try a different model.")
    if message.stop_reason == "max_tokens":
        logger.warning("%s hit max_tokens (%s) — output may be truncated", opt.model, kwargs["max_tokens"])
    text = "".join(block.text for block in message.content if block.type == "text")
    if not text.strip():
        raise RuntimeError("The AI model returned an empty response — please try again.")
    return text


async def test(model_id: str, effort: str) -> dict:
    """Send a tiny request to a model option; returns {ok, latency_ms, reply | error}."""
    opt = option(model_id)
    if opt is None:
        return {"ok": False, "error": "Unknown model."}
    start = time.monotonic()
    try:
        reply = await complete("Reply with exactly: OK", max_tokens=64,
                               choice=ActiveChoice(opt, effort if effort in EFFORTS else "low"))
    except Exception as e:                       # report every failure to the admin as text
        return {"ok": False, "latency_ms": int((time.monotonic() - start) * 1000), "error": str(e)}
    return {"ok": True, "latency_ms": int((time.monotonic() - start) * 1000), "reply": reply.strip()[:200]}
