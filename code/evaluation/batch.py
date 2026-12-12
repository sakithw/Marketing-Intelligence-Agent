"""Fingerprint-checked, ordered batch execution with atomic checkpoints."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from pathlib import Path
from typing import Any, Callable

from backend.repository import build_case_bundle
from evaluation.pipeline import run_agent_case


_LOCK = threading.Lock()
_FILE_LOCK = threading.RLock()


def execution_fingerprint(dataset_dir: str | Path, model_config: Any = None, code_dir: str | Path | None = None) -> str:
    """Hash campaign inputs, code/prompts, and non-secret model settings."""
    dataset = Path(dataset_dir).resolve()
    code = Path(code_dir).resolve() if code_dir else Path(__file__).resolve().parents[1]
    paths = []
    for root in (dataset, code):
        if not root.exists():
            continue
        for path in root.rglob("*"):
            if not path.is_file() or any(part in {".git", "__pycache__", ".pytest_cache", "venv", ".venv", "node_modules"} for part in path.parts):
                continue
            if root == dataset and not (path.suffix.lower() in {".csv", ".sqlite", ".db", ".md", ".jpg", ".jpeg", ".png", ".webp", ".mp4", ".webm"}):
                continue
            if root == dataset and path.name in {"output.csv", "sample_output.csv"}:
                continue
            if root == code and path.suffix.lower() not in {".py", ".md", ".json"}:
                continue
            paths.append(path)
    h = hashlib.sha256()
    for path in sorted(set(paths)):
        relative = str(path.relative_to(dataset if dataset in path.parents else code)).replace("\\", "/")
        h.update(relative.encode("utf-8"))
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                h.update(chunk)
    if model_config is not None:
        safe_config = {key: getattr(model_config, key, None) for key in ("base_url", "text_model", "vision_model", "reasoning_model", "fallback_model", "timeout_seconds", "max_concurrency", "rate_limit_rps", "max_tokens", "retry_limit", "repair_limit", "max_cost_usd", "prices_per_million", "capabilities", "limit", "interval")}
        if getattr(model_config, "client", None) is not None:
            config = model_config.client.config
            safe_config.update({key: getattr(config, key, None) for key in ("base_url", "text_model", "vision_model", "reasoning_model", "fallback_model", "timeout_seconds", "max_concurrency", "rate_limit_rps", "max_tokens", "retry_limit", "repair_limit", "max_cost_usd", "prices_per_million", "capabilities")})
        h.update(json.dumps(safe_config, sort_keys=True, default=str).encode("utf-8"))
    return h.hexdigest()


def run_agent_batch(case_ids: list[str], dataset_dir: str | Path, model_client: Any, *, workers: int = 1, case_timeout_seconds: float = 180.0, checkpoint_path: str | Path | None = None, fingerprint: str | None = None, progress: Callable[[int, int, str], None] | None = None) -> dict[str, Any]:
    ordered = [str(x) for x in case_ids]
    if len(ordered) != len(set(ordered)):
        raise ValueError("Selected case IDs contain duplicates.")
    if workers < 1 or case_timeout_seconds <= 0:
        raise ValueError("workers and case timeout must be positive.")
    digest = fingerprint or execution_fingerprint(dataset_dir, getattr(model_client, "config", None))
    checkpoint = Path(checkpoint_path).resolve() if checkpoint_path else None
    results = _load_checkpoint(checkpoint, digest)
    completed = {key for key, value in results.items() if key in ordered and value.get("status") == "complete" and isinstance(value.get("plan"), dict)}
    pending = [case_id for case_id in ordered if case_id not in completed]
    futures = {}
    started_at: dict[Any, float] = {}
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="marketing-agent") as pool:
        for case_id in pending:
            futures[pool.submit(_run_one, case_id, dataset_dir, model_client)] = case_id
        while futures:
            done, _ = wait(futures, timeout=min(0.2, case_timeout_seconds), return_when=FIRST_COMPLETED)
            now = time.monotonic()
            for future in list(futures):
                case_id = futures[future]
                if future in done:
                    try:
                        results[case_id] = future.result()
                    except Exception as exc:
                        results[case_id] = {"case_id": case_id, "status": "runner_error", "error": type(exc).__name__}
                    del futures[future]
                    if progress:
                        finished_count = sum(value.get("status") == "complete" for value in results.values())
                        progress(finished_count, len(ordered), case_id)
                    _save_checkpoint(checkpoint, digest, results)
                elif future.running() and now - started_at.setdefault(future, now) >= case_timeout_seconds:
                    future.cancel()
                    results[case_id] = {"case_id": case_id, "status": "case_timeout", "error": "Per-case timeout elapsed; worker cancellation is best effort."}
                    del futures[future]
                    _save_checkpoint(checkpoint, digest, results)
        # The context manager waits for running calls even after a timeout. This
        # is deliberate: no thread is abandoned while writing traces/checkpoints.
    plans = {case_id: results[case_id]["plan"] for case_id in ordered if case_id in results and results[case_id].get("status") == "complete" and isinstance(results[case_id].get("plan"), dict)}
    return {"fingerprint": digest, "case_ids": ordered, "results": results, "plans_in_order": [plans[x] for x in ordered if x in plans], "complete": len(plans) == len(ordered), "completed_count": len(plans)}


def _run_one(case_id, dataset_dir, model_client):
    bundle = build_case_bundle(case_id, dataset_dir)
    return run_agent_case(bundle, model_client)


def _load_checkpoint(path, fingerprint):
    if path is None or not path.is_file():
        return {}
    with _checkpoint_lock(path):
        payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("fingerprint") != fingerprint:
        raise ValueError("Checkpoint fingerprint does not match current data, code, prompts, and model configuration.")
    return payload.get("results", {}) if isinstance(payload.get("results"), dict) else {}


def _save_checkpoint(path, fingerprint, results):
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with _checkpoint_lock(path):
        fd, name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                json.dump({"fingerprint": fingerprint, "results": results}, handle, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(name, path)
        except Exception:
            try:
                os.unlink(name)
            except OSError:
                pass
            raise


class _checkpoint_lock:
    """Cross-process lock for checkpoint reads and atomic replacement."""
    def __init__(self, path): self.path = Path(str(path) + ".lock"); self.handle = None
    def __enter__(self):
        _FILE_LOCK.acquire()
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.handle = self.path.open("a+b")
            if os.name == "nt":
                import msvcrt
                if self.path.stat().st_size == 0: self.handle.write(b"0"); self.handle.flush()
                self.handle.seek(0); msvcrt.locking(self.handle.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle.fileno(), fcntl.LOCK_EX)
            return self
        except Exception:
            if self.handle: self.handle.close()
            _FILE_LOCK.release()
            raise
    def __exit__(self, *args):
        if os.name == "nt":
            import msvcrt
            self.handle.seek(0); msvcrt.locking(self.handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
        self.handle.close()
        _FILE_LOCK.release()
