"""Central default-deny LLM gateway. ALL external model calls must go through here.

Every piece of outgoing content must be a ClassifiedText. Anything that is not
explicitly MOCK / PUBLIC / APPROVED_SANITIZED is blocked. Content is also scanned
against hashed fingerprints of registered confidential documents, so relabelled
confidential text is still caught.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Callable

from config import settings
from utils import security_utils as su
from utils.security_utils import Classification, ClassifiedText


class LLMBlockedError(Exception):
    """Raised when the default-deny policy rejects an outgoing request."""

    def __init__(self, reason_code: str, message: str):
        super().__init__(message)
        self.reason_code = reason_code
        self.message = message


@dataclass
class GatewayResult:
    status: str            # "ok" | "offline"
    run_id: str
    model: str
    latency_ms: int
    text: str = ""
    data: dict | list | None = None


Transport = Callable[[str, list[dict], bool], str]  # (model, messages, json_mode) -> text


class LLMGateway:
    def __init__(self, transport: Transport | None = None, enabled: bool | None = None):
        self.enabled = settings.LLM_ENABLED if enabled is None else enabled
        self._transport = transport
        self.model = settings.LLM_MODEL

    # ---- policy ----
    def check_policy(self, system_prompt: str, items: list[ClassifiedText]) -> None:
        """Raise LLMBlockedError unless every item is allowed. Default-deny."""
        if su.find_confidential_overlap(system_prompt):
            raise LLMBlockedError("CONF_IN_SYSTEM_PROMPT",
                                  "Blocked: system prompt overlaps registered confidential content.")
        for it in items:
            if not isinstance(it, ClassifiedText):
                raise LLMBlockedError("UNCLASSIFIED", "Blocked: unclassified content (default-deny).")
            if not su.is_external_allowed(it.classification):
                raise LLMBlockedError(
                    "CLASSIFICATION_BLOCKED",
                    f"Blocked: content classified {it.classification.value} cannot be sent to an external LLM.")
            if it.meta.get("is_embedding_derived") and it.classification != Classification.APPROVED_SANITIZED:
                raise LLMBlockedError("EMBEDDING_DERIVED", "Blocked: embedding-derived chunk.")
            hit = su.find_confidential_overlap(it.text)
            if hit:
                raise LLMBlockedError(
                    "CONTENT_FINGERPRINT_MATCH",
                    "Blocked: content matches a registered confidential document "
                    "even though it was labelled as allowed.")

    # ---- call ----
    def complete(self, system_prompt: str, items: list[ClassifiedText], *, task: str = "",
                 json_mode: bool = False, required_keys: list[str] | None = None) -> GatewayResult:
        run_id = su.new_run_id()
        t0 = time.time()
        try:
            self.check_policy(system_prompt, items)
        except LLMBlockedError as e:
            su.audit("llm_request", run_id=run_id, request_status="BLOCKED",
                     reason_code=e.reason_code, model=self.model)
            raise

        if not self.enabled or not (self._transport or settings.LLM_API_KEY):
            su.audit("llm_request", run_id=run_id, request_status="OFFLINE", model="local-deterministic")
            return GatewayResult("offline", run_id, "local-deterministic", 0)

        messages = [{"role": "system", "content": system_prompt}] + [
            {"role": "user", "content": it.text} for it in items]
        transport = self._transport or self._openai_transport
        last_err = "unknown"
        models = [self.model]
        if settings.LLM_FALLBACK_MODEL and settings.LLM_FALLBACK_MODEL != self.model:
            models.append(settings.LLM_FALLBACK_MODEL)      # same security checks already passed for this request
        for mdl in models:
            for attempt in range(settings.LLM_MAX_RETRIES + 1):
                try:
                    text = transport(mdl, messages, json_mode)
                    data = None
                    if json_mode:
                        data = parse_json_strict(text)
                        missing = [k for k in (required_keys or []) if not isinstance(data, dict) or k not in data]
                        if missing:
                            raise ValueError("missing keys")
                    ms = int((time.time() - t0) * 1000)
                    su.audit("llm_request", run_id=run_id, request_status="OK", model=mdl, latency_ms=ms)
                    return GatewayResult("ok", run_id, mdl, ms, text=text, data=data)
                except ValueError:
                    last_err = "INVALID_JSON"
                except Exception:  # noqa: BLE001 - never include exception text (could echo prompt)
                    last_err = "TRANSPORT_ERROR"
                    break                      # no same-model retry: go to the fallback model right away
                time.sleep(0.2 * (attempt + 1))
            su.audit("llm_request", run_id=run_id, request_status="MODEL_FAILED", error_category=last_err, model=mdl)
        su.audit("llm_request", run_id=run_id, request_status="FAILED", error_category=last_err, model=self.model)
        raise RuntimeError(f"LLM call failed ({last_err}).")

    @staticmethod
    def _openai_transport(model: str, messages: list[dict], json_mode: bool) -> str:
        from openai import OpenAI
        client = OpenAI(api_key=settings.LLM_API_KEY, base_url=settings.LLM_BASE_URL,
                        timeout=settings.LLM_TIMEOUT_S, max_retries=0)
        kwargs = {"response_format": {"type": "json_object"}} if json_mode else {}
        r = client.chat.completions.create(model=model, messages=messages, temperature=0.2, **kwargs)
        return r.choices[0].message.content or ""


def parse_json_strict(text: str):
    """Parse JSON, tolerating a ```json fence. Raises ValueError otherwise."""
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except json.JSONDecodeError as e:
        raise ValueError("invalid json") from e
