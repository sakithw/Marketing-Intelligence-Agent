"""OpenAI-compatible stdlib client with bounded retries, budget guards and usage accounting."""
from __future__ import annotations

import json
import os
import random
import re
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from typing import Any, Mapping


GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
GEMINI_FREE_MODEL = "gemini-3.8-flash"


@dataclass(frozen=True)
class ModelConfig:
    base_url: str = "https://api.openai.com/v1"
    api_key_env: str = "MARKETING_AGENT_API_KEY"
    text_model: str = ""
    vision_model: str = ""
    reasoning_model: str = ""
    timeout_seconds: float = 45
    max_concurrency: int = 3
    rate_limit_rps: float = 0.0
    max_tokens: int = 1800
    retry_limit: int = 2
    repair_limit: int = 1
    retry_base_seconds: float = .5
    prices_per_million: Mapping[str, tuple[Decimal, Decimal]] = field(default_factory=dict)
    capabilities: Mapping[str, Mapping[str, bool]] = field(default_factory=dict)
    fallback_model: str = ""
    max_cost_usd: Decimal | None = None
    max_daily_requests: int = 0
    max_input_tokens_per_minute: int = 0
    gemini_project_id: str = ""
    free_only: bool = False
    free_tier_confirmed: bool = False
    gemini_key_project_confirmed: bool = False

    @classmethod
    def from_env(cls, env=None):
        values = os.environ if env is None else env
        free_only = _enabled(values.get("MARKETING_AGENT_FREE_ONLY", values.get("FREE_ONLY")))
        default_model = GEMINI_FREE_MODEL if free_only else ""
        try:
            prices = {name: (Decimal(str(price[0])), Decimal(str(price[1])))
                      for name, price in json.loads(values.get("MARKETING_AGENT_MODEL_PRICES", "{}")).items()}
        except Exception:
            prices = {}
        try:
            capabilities = json.loads(values.get("MARKETING_AGENT_MODEL_CAPABILITIES", "{}"))
        except ValueError:
            capabilities = {}
        if not isinstance(capabilities, dict):
            capabilities = {}
        if free_only:
            prices.setdefault(GEMINI_FREE_MODEL, (Decimal("0"), Decimal("0")))
        try:
            cost_limit = Decimal(values["MARKETING_AGENT_MAX_COST_USD"]) if values.get("MARKETING_AGENT_MAX_COST_USD") else None
            if cost_limit is not None and (not cost_limit.is_finite() or cost_limit < 0): cost_limit = None
        except (InvalidOperation, ValueError, TypeError):
            cost_limit = None
        repair_limit = _int_or_none(values.get("MARKETING_AGENT_REPAIR_LIMIT"))
        return cls(
            base_url=values.get("MARKETING_AGENT_API_BASE_URL", GEMINI_OPENAI_BASE_URL if free_only else cls.base_url).rstrip("/"),
            api_key_env=values.get("MARKETING_AGENT_API_KEY_ENV", "GEMINI_API_KEY" if free_only else cls.api_key_env),
            text_model=values.get("MARKETING_AGENT_TEXT_MODEL", default_model),
            vision_model=values.get("MARKETING_AGENT_VISION_MODEL", default_model),
            reasoning_model=values.get("MARKETING_AGENT_REASONING_MODEL", default_model),
            timeout_seconds=_num(values.get("MARKETING_AGENT_TIMEOUT_SECONDS"), 45.0),
            max_concurrency=_int(values.get("MARKETING_AGENT_MAX_CONCURRENCY"), 3),
            rate_limit_rps=max(0.0, _num(values.get("MARKETING_AGENT_RATE_LIMIT_RPS"), 0.0)),
            max_tokens=_int(values.get("MARKETING_AGENT_MAX_TOKENS"), 1800),
            retry_limit=max(0, _nonnegative_int(values.get("MARKETING_AGENT_RETRY_LIMIT"), 2)),
            repair_limit=min(1, _nonnegative_int(values.get("MARKETING_AGENT_REPAIR_LIMIT"), 1)),
            retry_base_seconds=_num(values.get("MARKETING_AGENT_RETRY_BASE_SECONDS"), .5),
            prices_per_million=prices,
            capabilities=capabilities if isinstance(capabilities, dict) else {},
            fallback_model=values.get("MARKETING_AGENT_FALLBACK_MODEL", ""),
            max_cost_usd=cost_limit,
            max_daily_requests=_nonnegative_int(values.get("MARKETING_AGENT_MAX_DAILY_REQUESTS"), 0),
            max_input_tokens_per_minute=_nonnegative_int(values.get("MARKETING_AGENT_MAX_INPUT_TOKENS_PER_MINUTE"), 0),
            gemini_project_id=str(values.get("MARKETING_AGENT_GEMINI_PROJECT_ID", "")).strip(),
            free_only=free_only,
            free_tier_confirmed=_enabled(values.get("MARKETING_AGENT_FREE_TIER_CONFIRMED")),
            gemini_key_project_confirmed=_enabled(values.get("MARKETING_AGENT_GEMINI_KEY_PROJECT_CONFIRMED")),
        )

    def model_for(self, task):
        if task in {"image", "video"} and self.vision_model: return self.vision_model
        if task in {"reasoning", "evaluation"} and self.reasoning_model: return self.reasoning_model
        return self.text_model or self.fallback_model

    def supports(self, model, capability, default=True):
        fallback = False if self.free_only else default
        model_capabilities = self.capabilities.get(model, {})
        if not isinstance(model_capabilities, Mapping):
            return bool(fallback)
        return bool(model_capabilities.get(capability, fallback))


@dataclass
class ModelResponse:
    content: str
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    model: str = ""
    input_tokens: int | None = None
    output_tokens: int | None = None
    estimated_cost_usd: str | None = None
    latency_ms: int = 0
    retry_count: int = 0
    raw_metadata: dict[str, Any] = field(default_factory=dict)
    total_tokens: int | None = None
    reasoning_tokens: int | None = None
    unaccounted_tokens: int | None = None
    reported_token_delta: int | None = None

    def json_object(self):
        text = self.content.strip(); fence = chr(96) * 3
        if text.startswith(fence):
            lines = text.splitlines()
            text = "\n".join(lines[1:-1] if lines[-1].startswith(fence) else lines[1:])
        value = json.loads(text)
        if not isinstance(value, dict): raise ValueError("response must be object")
        return value


class ModelAPIError(RuntimeError):
    def __init__(self, message, status=None, retryable=False):
        super().__init__(message); self.status = status; self.retryable = retryable


class ModelClient:
    def __init__(self, config=None, *, opener=None, sleeper=time.sleep, jitter=random.random, clock=time.monotonic):
        self.config = config or ModelConfig.from_env()
        self.opener = opener or urllib.request.urlopen
        self.sleep = sleeper; self.jitter = jitter; self.clock = clock
        self.sem = threading.BoundedSemaphore(max(1, self.config.max_concurrency))
        self.lock = threading.Lock(); self.usage = []; self.requests = set()
        self._reserved_cost = Decimal(0); self._budget_spend = Decimal(0)
        self._attempt_interval = 1.0 / self.config.rate_limit_rps if self.config.rate_limit_rps > 0 else 0.0
        self._next_attempt = 0.0; self._attempt_count = 0; self._input_token_reservations = []

    def register_request(self, case_id):
        if case_id is not None:
            with self.lock: self.requests.add(str(case_id))

    def complete(self, messages, *, task="text", model=None, tools=None, response_format=None, max_tokens=None, case_id=None):
        selected_model = model or self.config.model_for(task)
        if not selected_model: raise ModelAPIError("No model configured")
        if self.config.free_only:
            self._enforce_free_only(selected_model)
        key = os.environ.get(self.config.api_key_env, "")
        if not key: raise ModelAPIError("Missing configured API key environment variable")
        output_limit = max_tokens or self.config.max_tokens
        body = {"model": selected_model, "messages": list(messages), "max_tokens": output_limit}
        if response_format and self.config.supports(selected_model, "json_mode"): body["response_format"] = dict(response_format)
        if tools and self.config.supports(selected_model, "tools"): body.update(tools=list(tools), tool_choice="auto")
        request = urllib.request.Request(self._url(), data=json.dumps(body, ensure_ascii=False).encode(), method="POST",
                                         headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
        start = time.monotonic(); retries = 0
        with self.sem:
            reservation = self._reserve_budget(selected_model, body, output_limit)
            while True:
                retry_after = None
                retry_status = None
                try:
                    self._pace_attempt(body)
                except ModelAPIError as error:
                    self._finish_budget(reservation, None)
                    self._record_failure(case_id, task, selected_model, retries, start, None, "admission_limit")
                    raise error
                try:
                    with self.opener(request, timeout=self.config.timeout_seconds) as response:
                        payload = json.loads(response.read().decode("utf-8"))
                    result = self._parse(payload, selected_model, retries, start)
                    self._finish_budget(reservation, result.estimated_cost_usd)
                    self._record({"case_id": case_id, "task": task, "model": result.model,
                                  "input_tokens": result.input_tokens, "output_tokens": result.output_tokens,
                                  "total_tokens": result.total_tokens, "reasoning_tokens": result.reasoning_tokens,
                                  "unaccounted_tokens": result.unaccounted_tokens,
                                  "reported_token_delta": result.reported_token_delta,
                                  "estimated_cost_usd": result.estimated_cost_usd, "latency_ms": result.latency_ms,
                                  "retry_count": retries, "attempts": retries + 1, "failed": False,
                                  "budget_reserve_usd": str(reservation) if reservation is not None else None})
                    return result
                except urllib.error.HTTPError as error:
                    status = int(error.code); retryable = status == 429 or status >= 500
                    retry_status = status
                    retry_after = error.headers.get("Retry-After") if error.headers else None
                    raw = error.read(); error.close(); message = _provider_error(raw, key)
                    if status == 429 and re.search(r"quota|resource[_ -]?exhausted|daily limit|requests per day|tokens per minute", message, re.I):
                        self._finish_budget(reservation, None)
                        self._record_failure(case_id, task, selected_model, retries, start, status, "quota_exhausted")
                        raise ModelAPIError("Provider reported quota exhaustion; retry stopped", status, False) from None
                    if not retryable or retries >= self.config.retry_limit:
                        self._finish_budget(reservation, None)
                        self._record_failure(case_id, task, selected_model, retries, start, status, "provider_http")
                        raise ModelAPIError(f"Provider HTTP {status}: {message}", status, retryable) from None
                except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as error:
                    if retries >= self.config.retry_limit:
                        self._finish_budget(reservation, None)
                        self._record_failure(case_id, task, selected_model, retries, start, None, type(error).__name__)
                        raise ModelAPIError(_redact(str(error), key), retryable=True) from None
                except (json.JSONDecodeError, KeyError, IndexError, TypeError) as error:
                    self._finish_budget(reservation, None)
                    self._record_failure(case_id, task, selected_model, retries, start, None, "invalid_response_" + type(error).__name__)
                    raise ModelAPIError("Invalid provider response: " + type(error).__name__) from None
                except Exception as error:
                    self._finish_budget(reservation, None)
                    self._record_failure(case_id, task, selected_model, retries, start, None, "provider_error_" + type(error).__name__)
                    raise ModelAPIError("Provider request failed: " + type(error).__name__) from None
                delay = _retry_after_seconds(retry_after)
                if delay is None: delay = self.config.retry_base_seconds * (2 ** retries) * (.75 + .5 * self.jitter())
                if delay > 60.0:
                    self._finish_budget(reservation, None)
                    self._record_failure(case_id, task, selected_model, retries, start, retry_status, "retry_after_exceeds_wait")
                    raise ModelAPIError("Provider Retry-After exceeds the local 60-second retry wait limit; retry stopped", retry_status, True) from None
                self.sleep(max(0.0, delay)); retries += 1

    def complete_json(self, messages, **kwargs):
        result = self.complete(messages, response_format={"type": "json_object"}, **kwargs)
        return result.json_object(), result

    def usage_report(self):
        with self.lock:
            rows = [dict(row) for row in self.usage]
            request_count = len(self.requests); spend = self._budget_spend; attempts = self._attempt_count
            now = self.clock()
            self._input_token_reservations = [(at, count) for at, count in self._input_token_reservations if now - at < 60.0]
            input_reserved = sum(tokens for _, tokens in self._input_token_reservations)
        successful = [row for row in rows if not row.get("failed")]
        costs = [row["estimated_cost_usd"] for row in successful]
        cost = (str(sum((Decimal(value) for value in costs), Decimal(0)))
                if costs and all(value is not None for value in costs)
                else None if self.config.free_only or costs else "0")
        by_model = {}
        for row in rows:
            model = row["model"]
            item = by_model.setdefault(model, {"calls": 0, "failed_calls": 0, "retry_attempts": 0, "input_tokens": [], "output_tokens": [], "total_tokens": [], "reasoning_tokens": [], "unaccounted_tokens": [], "reported_token_delta": [], "costs": []})
            item["calls"] += 1; item["failed_calls"] += int(bool(row.get("failed"))); item["retry_attempts"] += int(row.get("retry_count", 0))
            item["input_tokens"].append(None if row.get("failed") else row["input_tokens"])
            item["output_tokens"].append(None if row.get("failed") else row["output_tokens"])
            fallback_total = row.get("input_tokens") + row.get("output_tokens") if row.get("input_tokens") is not None and row.get("output_tokens") is not None else None
            item["total_tokens"].append(None if row.get("failed") else row.get("total_tokens") if row.get("total_tokens") is not None else fallback_total)
            item["reasoning_tokens"].append(None if row.get("failed") else row.get("reasoning_tokens"))
            item["unaccounted_tokens"].append(None if row.get("failed") else row.get("unaccounted_tokens"))
            item["reported_token_delta"].append(None if row.get("failed") else row.get("reported_token_delta"))
            item["costs"].append(None if row.get("failed") else row["estimated_cost_usd"])
        for item in by_model.values():
            for key in ("input_tokens", "output_tokens", "total_tokens", "reasoning_tokens", "unaccounted_tokens", "reported_token_delta"):
                item[key] = _total(item.pop(key))
            values = item.pop("costs")
            item["estimated_cost_usd"] = str(sum((Decimal(value) for value in values), Decimal(0))) if values and all(value is not None for value in values) else None
        requests = request_count or len({row["case_id"] for row in rows if row.get("case_id") is not None})
        input_tokens = _sum(successful, "input_tokens"); output_tokens = _sum(successful, "output_tokens")
        total_tokens = _sum_reported_total(successful)
        reasoning_tokens = _sum(successful, "reasoning_tokens")
        unaccounted_tokens = _sum(successful, "unaccounted_tokens")
        reported_token_delta = _sum(successful, "reported_token_delta")
        return {"calls": len(rows), "successful_calls": len(successful), "failed_calls": len(rows) - len(successful),
                "retry_attempts": sum(int(row.get("retry_count", 0)) for row in rows), "attempts": sum(int(row.get("attempts", 1)) for row in rows),
                "requests": requests, "records": rows, "by_model": by_model, "input_tokens": input_tokens,
                "output_tokens": output_tokens, "total_tokens": total_tokens,
                "reasoning_tokens": reasoning_tokens, "unaccounted_tokens": unaccounted_tokens,
                "reported_token_delta": reported_token_delta,
                "average_input_tokens_per_request": input_tokens / requests if input_tokens is not None and requests else None,
                "average_output_tokens_per_request": output_tokens / requests if output_tokens is not None and requests else None,
                "estimated_cost_usd": cost, "estimated_cost_per_request_usd": str(Decimal(cost) / requests) if cost is not None and requests else None,
                "budget_limit_usd": str(self.config.max_cost_usd) if self.config.max_cost_usd is not None else None,
                "budget_spend_estimate_usd": str(spend),
                "attempts_admitted": attempts,
                "max_daily_requests": self.config.max_daily_requests or None,
                "max_input_tokens_per_minute": self.config.max_input_tokens_per_minute or None,
                "input_token_quota_units_last_60s": input_reserved,
                "cost_basis": "configured_free_tier_price_assumption" if self.config.free_only else "configured_provider_prices",
                "actual_billing_cost_usd": None}

    def _url(self):
        base = self.config.base_url.rstrip("/")
        return base if base.endswith("/chat/completions") else base + "/chat/completions"

    def _enforce_free_only(self, selected_model):
        if not self.config.free_tier_confirmed:
            raise ModelAPIError("FREE_ONLY requires confirmation that this Gemini API project is on the Free tier; no request was sent")
        if not self.config.gemini_project_id or not self.config.gemini_key_project_confirmed:
            raise ModelAPIError("FREE_ONLY requires the exact Gemini project ID and confirmation that GEMINI_API_KEY belongs to it; no request was sent")
        if self.config.base_url.rstrip("/") != GEMINI_OPENAI_BASE_URL or self.config.api_key_env != "GEMINI_API_KEY":
            raise ModelAPIError("FREE_ONLY permits only Google's Gemini OpenAI-compatible endpoint and GEMINI_API_KEY; no request was sent")
        if selected_model != GEMINI_FREE_MODEL or self.config.fallback_model:
            raise ModelAPIError("FREE_ONLY permits only gemini-3.8-flash and disables all model fallbacks; no request was sent")
        if not self.config.rate_limit_rps > 0:
            raise ModelAPIError("FREE_ONLY requires a project-verified positive request rate; no request was sent")
        if self.config.max_daily_requests <= 0:
            raise ModelAPIError("FREE_ONLY requires a project-verified daily request ceiling; no request was sent")
        if self.config.max_input_tokens_per_minute <= 0:
            raise ModelAPIError("FREE_ONLY requires a project-verified input TPM ceiling; no request was sent")
        prices = self.config.prices_per_million.get(GEMINI_FREE_MODEL)
        if prices is None or len(prices) != 2 or any(value != 0 for value in prices):
            raise ModelAPIError("FREE_ONLY requires the verified free-tier zero-price model entry; no request was sent")
        if self.config.model_for("text") != GEMINI_FREE_MODEL or self.config.model_for("reasoning") != GEMINI_FREE_MODEL or self.config.model_for("image") != GEMINI_FREE_MODEL:
            raise ModelAPIError("FREE_ONLY requires gemini-3.8-flash for text, reasoning, and image tasks; no request was sent")
        capabilities = self.config.capabilities.get(GEMINI_FREE_MODEL, {})
        if not isinstance(capabilities, Mapping) or any(capabilities.get(name) is not True for name in ("tools", "json_mode", "vision")):
            raise ModelAPIError("FREE_ONLY requires verified tools, JSON mode, and vision capabilities; no request was sent")

    def _pace_attempt(self, body):
        # Prompt, tool declarations and response format are serialized as a
        # conservative input-token reservation; provider usage remains authoritative.
        input_payload = {key: body[key] for key in ("messages", "tools", "response_format") if key in body}
        input_reservation = len(json.dumps(input_payload, ensure_ascii=False, default=str).encode("utf-8"))
        token_limit = self.config.max_input_tokens_per_minute
        if token_limit > 0 and input_reservation > token_limit:
            raise ModelAPIError("Single request exceeds the configured input-token-per-minute ceiling; no request was sent")
        while True:
            with self.lock:
                now = self.clock()
                self._input_token_reservations = [(at, count) for at, count in self._input_token_reservations if now - at < 60.0]
                if self.config.max_daily_requests > 0 and self._attempt_count >= self.config.max_daily_requests:
                    raise ModelAPIError("Configured daily provider-attempt ceiling reached; no request was sent")
                projected = sum(count for _, count in self._input_token_reservations) + input_reservation
                token_delay = 0.0
                if token_limit > 0 and projected > token_limit:
                    token_delay = max(0.0, self._input_token_reservations[0][0] + 60.0 - now)
                rate_delay = max(0.0, self._next_attempt - now)
                delay = max(token_delay, rate_delay)
                if delay <= 0:
                    self._attempt_count += 1
                    self._input_token_reservations.append((now, input_reservation))
                    if self._attempt_interval:
                        self._next_attempt = max(self._next_attempt, now) + self._attempt_interval
                    return
            self.sleep(delay)

    def _reserve_budget(self, model, body, max_tokens):
        limit = self.config.max_cost_usd
        if limit is None: return None
        prices = self.config.prices_per_million.get(model)
        if prices is None: raise ModelAPIError("Cost limit requires configured prices for the selected model")
        serialized = len(json.dumps(body, ensure_ascii=False, default=str).encode("utf-8"))
        input_tokens_upper_bound = serialized
        reserve = (prices[0] * input_tokens_upper_bound + prices[1] * max_tokens) / Decimal(1_000_000)
        with self.lock:
            if self._budget_spend + self._reserved_cost + reserve > limit:
                raise ModelAPIError("Configured model cost limit would be exceeded")
            self._reserved_cost += reserve
        return reserve

    def _finish_budget(self, reservation, actual):
        if reservation is None: return
        with self.lock:
            self._reserved_cost = max(Decimal(0), self._reserved_cost - reservation)
            self._budget_spend += Decimal(actual) if actual is not None else reservation

    def _record(self, row):
        with self.lock: self.usage.append(row)

    def _record_failure(self, case_id, task, model, retries, start, status, error):
        self._record({"case_id": case_id, "task": task, "model": model, "input_tokens": None, "output_tokens": None,
                      "estimated_cost_usd": None, "latency_ms": round((time.monotonic() - start) * 1000),
                      "retry_count": retries, "attempts": retries + 1, "failed": True,
                      "http_status": status, "error_type": error})

    def _parse(self, payload, requested_model, retries, start):
        choice = payload["choices"][0]; message = choice.get("message", {}); content = message.get("content") or ""
        if isinstance(content, list): content = "".join(str(item.get("text", "")) for item in content if isinstance(item, dict))
        calls = []
        for item in message.get("tool_calls") or []:
            function = item.get("function", {}); arguments = function.get("arguments", "{}")
            try: arguments = json.loads(arguments) if isinstance(arguments, str) else arguments
            except ValueError: arguments = {"_invalid_arguments": True}
            calls.append({"id": str(item.get("id", "")), "name": str(function.get("name", "")), "arguments": arguments})
        usage = payload.get("usage") or {}
        input_tokens = _int_or_none(usage.get("prompt_tokens", usage.get("input_tokens")))
        output_tokens = _int_or_none(usage.get("completion_tokens", usage.get("output_tokens")))
        reported_total = _int_or_none(usage.get("total_tokens", usage.get("totalTokenCount")))
        completion_details = usage.get("completion_tokens_details") or {}
        reasoning_tokens = _int_or_none(completion_details.get("reasoning_tokens", completion_details.get("thinking_tokens")))
        accounted = input_tokens + output_tokens if input_tokens is not None and output_tokens is not None else None
        token_delta = reported_total - accounted if reported_total is not None and accounted is not None else None
        unaccounted_tokens = token_delta
        if token_delta not in (None, 0) and reasoning_tokens is not None and reported_total == accounted + reasoning_tokens:
            unaccounted_tokens = 0
        actual_model = str(payload.get("model", requested_model)); prices = self.config.prices_per_million.get(actual_model, self.config.prices_per_million.get(requested_model))
        billable_output = output_tokens
        if token_delta not in (None, 0):
            if reasoning_tokens is not None and reported_total == accounted + reasoning_tokens:
                billable_output = output_tokens + reasoning_tokens
            else:
                billable_output = None
        cost = (str((prices[0] * input_tokens + prices[1] * billable_output) / Decimal(1_000_000))
                if prices and input_tokens is not None and billable_output is not None else None)
        if self.config.free_only and prices == (Decimal("0"), Decimal("0")):
            cost = None
        return ModelResponse(str(content), calls, actual_model, input_tokens, output_tokens, cost,
                             round((time.monotonic() - start) * 1000), retries,
                             {"finish_reason": choice.get("finish_reason"), "provider_id": payload.get("id")},
                             total_tokens=reported_total, reasoning_tokens=reasoning_tokens,
                             unaccounted_tokens=unaccounted_tokens, reported_token_delta=token_delta)


class MockModelClient:
    def __init__(self, responses=()): self.responses = list(responses); self.calls = []; self.requests = set()
    def register_request(self, case_id):
        if case_id is not None: self.requests.add(str(case_id))
    def complete(self, messages, **kwargs):
        self.calls.append({"messages": list(messages), **kwargs})
        if not self.responses: raise ModelAPIError("Mock response queue empty")
        value = self.responses.pop(0)
        if isinstance(value, Exception): raise value
        if isinstance(value, ModelResponse): return value
        if isinstance(value, Mapping) and "content" in value:
            return ModelResponse(str(value.get("content", "")), list(value.get("tool_calls", [])), str(value.get("model", "mock")),
                                 value.get("input_tokens"), value.get("output_tokens"), value.get("estimated_cost_usd"),
                                 int(value.get("latency_ms", 0)), int(value.get("retry_count", 0)))
        return ModelResponse(json.dumps(value, ensure_ascii=False) if isinstance(value, Mapping) else str(value), model="mock")
    def complete_json(self, messages, **kwargs):
        result = self.complete(messages, **kwargs); return result.json_object(), result


def _int(value, default):
    try:
        parsed = int(value); return parsed if parsed > 0 else default
    except (ValueError, TypeError): return default


def _nonnegative_int(value, default):
    try:
        parsed = int(value)
        return parsed if parsed >= 0 else default
    except (ValueError, TypeError):
        return default


def _retry_after_seconds(value, *, now=None):
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except (ValueError, TypeError):
        pass
    try:
        retry_at = parsedate_to_datetime(str(value))
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=timezone.utc)
        current = now or datetime.now(timezone.utc)
        return max(0.0, (retry_at - current).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return None


def _enabled(value):
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _num(value, default):
    try:
        parsed = float(value); return parsed if parsed > 0 else default
    except (ValueError, TypeError): return default


def _int_or_none(value):
    try: return int(value) if value is not None else None
    except (ValueError, TypeError): return None


def _sum(rows, key):
    values = [row.get(key) for row in rows]
    return sum(values) if values and all(value is not None for value in values) else 0 if not values else None


def _sum_reported_total(rows):
    values = []
    for row in rows:
        total = row.get("total_tokens")
        if total is None and row.get("input_tokens") is not None and row.get("output_tokens") is not None:
            total = row["input_tokens"] + row["output_tokens"]
        values.append(total)
    return sum(values) if values and all(value is not None for value in values) else 0 if not values else None


def _total(values):
    return sum(values) if values and all(value is not None for value in values) else None


def _redact(text, key):
    if key: text = text.replace(key, "[REDACTED]")
    return re.sub(r"(?i)bearer\s+[^\s,;]+|\bsk-[A-Za-z0-9_-]{12,}\b", "[REDACTED]", text)[:300]


def _provider_error(raw, key):
    try: message = json.loads(raw.decode("utf-8", errors="replace")).get("error", {}).get("message", "provider error")
    except Exception: message = "provider error"
    return _redact(str(message), key)
