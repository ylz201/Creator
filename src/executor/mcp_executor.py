from __future__ import annotations

import time
import json
from dataclasses import dataclass
from typing import Any, Dict, Optional, List
import re

from ..telemetry import events as otel
from .selectors import resolve_locator


@dataclass
class Locator:
    kind: str  # 'semantic' | 'css' | 'xpath' | 'a11y'
    role: Optional[str] = None
    name: Optional[str] = None
    text: Optional[str] = None
    aria_label: Optional[str] = None
    css: Optional[str] = None
    xpath: Optional[str] = None
    data_testid: Optional[str] = None


@dataclass
class RetryPolicy:
    max_attempts: int = 2
    backoff_ms: int = 250
    jitter_ms: int = 100


@dataclass
class PlanStep:
    id: str
    run_id: str
    action: str
    args: Dict[str, Any]
    timeout_ms: int = 10000
    retry: RetryPolicy = RetryPolicy()
    success_predicate: Optional[Dict[str, Any]] = None
    skill_ref: Optional[Dict[str, Any]] = None
    security_policy: Optional[Dict[str, Any]] = None


class StepFailure(Exception):
    def __init__(self, message: str, sfc: Dict[str, Any]):
        super().__init__(message)
        self.sfc = sfc


class MCPClient:
    """
    Minimal interface for a Chrome DevTools MCP client.
    Replace body with a real JSON-RPC client to your MCP server.
    """

    def __init__(self):
        pass

    # --- Tool wrappers (stubs) ---
    def navigate_page(self, url: str, timeout: Optional[int] = None) -> Dict[str, Any]:
        return {"ok": True, "url": url}

    def click(self, locator: Dict[str, Any]) -> Dict[str, Any]:
        return {"ok": True}

    def fill(self, locator: Dict[str, Any], value: str) -> Dict[str, Any]:
        return {"ok": True}

    def wait_for(self, text: str, timeout: Optional[int] = None) -> Dict[str, Any]:
        return {"ok": True}

    def wait_for_locator(self, locator: Dict[str, Any], timeout_ms: int) -> Dict[str, Any]:
        """Placeholder for a semantic locator wait implemented by MCP wait_for/take_snapshot."""
        return {"ok": True}

    def wait_for_network_idle(self, timeout_ms: int) -> Dict[str, Any]:
        return {"ok": True, "waited_ms": timeout_ms}

    def take_snapshot(self, verbose: bool = False) -> Dict[str, Any]:
        return {"ok": True, "snapshot": ""}

    def take_screenshot(self) -> Dict[str, Any]:
        return {"ok": True, "screenshot_b64": ""}

    def list_network_requests(self) -> List[Dict[str, Any]]:
        return []


class ExecutionAgent:
    def __init__(self, mcp: MCPClient):
        self.mcp = mcp

    # --- Public API ---
    def run_step(self, step: PlanStep) -> Dict[str, Any]:
        with otel.span_step(step.run_id, step.id, step.action) as span:
            otel.event_step_start(step.run_id, step.id, step.action, step.args)
            try:
                if step.action == "navigate":
                    res = self._navigate(step)
                elif step.action in ("click", "fill", "submit"):
                    res = self._interactive(step)
                elif step.action in ("wait_visible", "wait_exists", "wait_network_idle"):
                    res = self._wait(step)
                else:
                    res = {"ok": False, "error": f"Unsupported action {step.action}"}

                if not res.get("ok"):
                    raise self._failure_from_context(step, res.get("error", "Unknown error"))

                otel.event_step_end(step.run_id, step.id, "SUCCESS", res)
                return res
            except StepFailure as e:
                otel.event_sfc(step.run_id, step.id, e.sfc)
                otel.event_step_end(step.run_id, step.id, "FAILURE", {"error": str(e)})
                raise

    # --- Internals ---
    def _navigate(self, step: PlanStep) -> Dict[str, Any]:
        url = step.args.get("url")
        if not url:
            return {"ok": False, "error": "Missing url"}
        return self.mcp.navigate_page(url, timeout=step.timeout_ms)

    def _wait(self, step: PlanStep) -> Dict[str, Any]:
        # Placeholder: In real impl, add network idle / DOM condition waits
        action = step.action
        if action == "wait_network_idle":
            return self.mcp.wait_for_network_idle(step.timeout_ms)

        locator = step.args.get("locator")
        if not locator:
            return {"ok": False, "error": "Missing locator"}

        wait_result = self.mcp.wait_for_locator(locator, step.timeout_ms)
        if wait_result.get("ok"):
            return wait_result

        # Inspect snapshot for security blocks before returning timeout
        snap = self.mcp.take_snapshot(verbose=True)
        snapshot_text = snap.get("snapshot", "")
        if self._detect_security_checkpoint(snapshot_text):
            return {"ok": False, "error": "Security checkpoint detected"}

        return {"ok": False, "error": f"Timeout waiting for {action}"}

    def _interactive(self, step: PlanStep) -> Dict[str, Any]:
        action = step.action
        locator = step.args.get("locator")
        if not locator:
            return {"ok": False, "error": "Missing locator"}

        attempts = 0
        last_error: Optional[str] = None
        while attempts < step.retry.max_attempts:
            attempts += 1
            try:
                # Try resolved concrete locators in priority order
                candidates = resolve_locator(locator)
                for cand in candidates:
                    if action == "fill":
                        value = step.args.get("text", "")
                        res = self.mcp.fill(cand, value)
                    elif action in ("click", "submit"):
                        res = self.mcp.click(cand)
                    else:
                        return {"ok": False, "error": f"Unsupported interactive action {action}"}

                    if res.get("ok"):
                        return res

                # No candidate worked, raise to trigger self-heal or retry
                last_error = "LocatorNotFound: no candidates matched"
                raise RuntimeError(last_error)
            except Exception as e:  # capture failure, attempt self-heal once
                last_error = str(e)
                # Attempt self-heal on locator issues
                if "LocatorNotFound" in last_error or "not found" in last_error.lower():
                    alt = self._self_heal_locator(locator)
                    if alt:
                        locator = alt
                        continue
                # backoff
                time.sleep((step.retry.backoff_ms + _jitter(step.retry.jitter_ms)) / 1000.0)

        # Fully failed; build SFC
        raise self._failure_from_context(step, last_error or "Interactive step failed")

    def _self_heal_locator(self, locator: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Prototype: try simple heuristics first, else fall back to LLM-based proposal.
        Heuristics:
          - If semantic button name, try data-testid and lowercased text snippet.
          - If role provided, try a role+name case-insensitive match format.
        """
        try:
            snap = self.mcp.take_snapshot(verbose=True).get("snapshot", "")
        except Exception:
            snap = ""

        # Heuristic alt: data-testid contains normalized name
        name = (locator.get("name") or locator.get("text") or "").strip()
        if name:
            token = name.lower().replace(" ", "")
            alt_css = f"[data-testid*=\"{token}\" i]"
            if token:
                return {"kind": "css", "css": alt_css}

        # Heuristic alt: role+name accessible selector proxy
        role = locator.get("role")
        if role and name:
            return {"kind": "a11y", "role": role, "name": name}

        # Fallback: return None to signal no alt found
        return None

    def _locator_maybe_present(self, locator: Dict[str, Any], snapshot_text: str) -> bool:
        # Primitive presence check against snapshot text
        if locator.get("name") and locator["name"].lower() in snapshot_text.lower():
            return True
        if locator.get("text") and locator["text"].lower() in snapshot_text.lower():
            return True
        return False

    def _failure_from_context(self, step: PlanStep, message: str, error_hint: Optional[str] = None) -> StepFailure:
        # Collect SFC payload from MCP client
        snap = self.mcp.take_snapshot(verbose=True)
        screenshot = self.mcp.take_screenshot()
        net = self.mcp.list_network_requests()

        snapshot_text = snap.get("snapshot", "") or ""
        auto_security = self._detect_security_checkpoint(snapshot_text)
        error_type = error_hint or ("SecurityCheckDetected" if auto_security else self._classify_error(message))

        annotations: Dict[str, Any] = {}
        if error_type == "SecurityCheckDetected" and step.skill_ref:
            annotations["blocked_skill"] = step.skill_ref.get("id")
        if auto_security:
            annotations.setdefault("predicates", []).append({
                "name": "security_blocked",
                "args": [step.skill_ref.get("id") if step.skill_ref else "unknown"]
            })

        sfc = {
            "failed_step": {
                "id": step.id,
                "action": step.action,
                "args": step.args,
            },
            "error_type": error_type,
            "error_message": message,
            "environment_snapshot": {
                "dom_snapshot": snapshot_text,
                "screenshot_b64": screenshot.get("screenshot_b64"),
                "last_network_log": net[-20:] if net else []
            },
            "annotations": annotations or None
        }
        return StepFailure(message, sfc)

    @staticmethod
    def _classify_error(message: str) -> str:
        msg = message.lower() if message else ""
        if "timeout" in msg:
            return "Timeout"
        if "network" in msg:
            return "NetworkError"
        if "locator" in msg or "not found" in msg:
            return "LocatorNotFound"
        if "security" in msg or "captcha" in msg or "verify" in msg:
            return "SecurityCheckDetected"
        return "ExecutionError"

    @staticmethod
    def _detect_security_checkpoint(snapshot_text: str) -> bool:
        if not snapshot_text:
            return False
        patterns = [r"security check", r"verify to continue", r"captcha", r"puzzle", r"are you human"]
        lower = snapshot_text.lower()
        return any(re.search(pat, lower) for pat in patterns)


def _jitter(max_ms: int) -> int:
    if max_ms <= 0:
        return 0
    # simple deterministic jitter for prototype
    return int((time.time() * 1000) % max_ms)
