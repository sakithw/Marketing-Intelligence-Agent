"""Rate-limited and optionally cost-capped wrapper for the model client."""

from __future__ import annotations

import json
import threading
import time
from decimal import Decimal
from typing import Any

from agent.model_client import ModelAPIError


class GuardedModelClient:
    """Wrap a model client with a per-call rate limit and conservative cost cap."""
    def __init__(self, client: Any, *, max_run_cost_usd: Decimal | str | None = None, requests_per_second: float | None = None):
        self.client = client
        self.config = client.config
        configured_cost = max_run_cost_usd if max_run_cost_usd is not None else getattr(self.config, "max_cost_usd", None)
        self.limit = Decimal(str(configured_cost)) if configured_cost is not None else None
        configured_rps = requests_per_second if requests_per_second is not None else getattr(self.config, "rate_limit_rps", 0.0)
        self.interval = 1.0 / float(configured_rps) if configured_rps and configured_rps > 0 else 0.0
        self._lock = threading.Lock()
        self._reserved = Decimal("0")
        self._spent = Decimal("0")
        self._next_request = 0.0

    @property
    def usage(self):
        return getattr(self.client, "usage", [])

    def register_request(self, case_id):
        if hasattr(self.client, "register_request"):
            self.client.register_request(case_id)

    def complete(self, messages, **kwargs):
        reserve = self._reserve_cost(messages, kwargs)
        reserved = self.limit is not None
        try:
            with self._lock:
                delay = max(0.0, self._next_request - time.monotonic())
                self._next_request = max(self._next_request, time.monotonic()) + self.interval
            if delay:
                time.sleep(delay)
            response = self.client.complete(messages, **kwargs)
            actual = getattr(response, "estimated_cost_usd", None)
            with self._lock:
                self._reserved -= reserve
                reserved = False
                charge = Decimal(str(actual)) if actual is not None else reserve
                self._spent += charge
                if self.limit is not None and self._spent > self.limit:
                    # The conservative reservation should prevent this; report
                    # the overrun as an explicit error rather than hide it.
                    raise ModelAPIError("Estimated model usage exceeded the configured run-cost limit")
            return response
        except Exception:
            if reserved:
                with self._lock:
                    self._reserved -= reserve
            raise

    def complete_json(self, messages, **kwargs):
        response = self.complete(messages, **kwargs)
        return response.json_object(), response

    def usage_report(self):
        report = self.client.usage_report() if hasattr(self.client, "usage_report") else {"actual_usage": "unavailable"}
        return {**report, "run_cost_guard": {"limit_usd": str(self.limit) if self.limit is not None else None, "estimated_spend_usd": str(self._spent), "reserved_usd": str(self._reserved), "rate_limit_interval_seconds": self.interval}}

    def _reserve_cost(self, messages, kwargs):
        if self.limit is None:
            return Decimal("0")
        task = kwargs.get("task", "text")
        model = kwargs.get("model") or self.config.model_for(task)
        prices = self.config.prices_per_million.get(model)
        if not model or not prices:
            raise ModelAPIError("Run-cost cap requires an explicit price for the configured model; no request was sent")
        # UTF-8 bytes are a conservative upper bound for input token count.
        input_upper = len(json.dumps(messages, ensure_ascii=False, default=str).encode("utf-8"))
        output_upper = int(kwargs.get("max_tokens") or self.config.max_tokens)
        reserve = (prices[0] * input_upper + prices[1] * output_upper) / Decimal(1_000_000)
        with self._lock:
            if self._spent + self._reserved + reserve > self.limit:
                raise ModelAPIError("Estimated request would exceed the configured run-cost limit; no request was sent")
            self._reserved += reserve
        return reserve
