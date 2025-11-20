from __future__ import annotations

import contextlib
from typing import Any, Dict

from opentelemetry import trace

tracer = trace.get_tracer(__name__)


@contextlib.contextmanager
def span_run(run_id: str):
    with tracer.start_as_current_span("web.agent.run", attributes={"agent.run.id": run_id}) as span:
        yield span


@contextlib.contextmanager
def span_step(run_id: str, step_id: str, action: str):
    attrs = {"agent.run.id": run_id, "agent.step.id": step_id, "plan.action": action}
    with tracer.start_as_current_span("web.agent.step", attributes=attrs) as span:
        yield span


def event_step_start(run_id: str, step_id: str, action: str, args: Dict[str, Any]) -> None:
    span = trace.get_current_span()
    span.add_event(
        name="web.agent.step.start",
        attributes={
            "agent.run.id": run_id,
            "agent.step.id": step_id,
            "plan.action": action,
            "plan.args": _safe_args(args),
        },
    )


def event_step_end(run_id: str, step_id: str, outcome: str, result: Dict[str, Any]) -> None:
    span = trace.get_current_span()
    span.add_event(
        name="web.agent.step.end",
        attributes={
            "agent.run.id": run_id,
            "agent.step.id": step_id,
            "outcome": outcome,
            "result": _truncate(result),
        },
    )
    if outcome == "FAILURE":
        span.set_attribute("error", True)


def event_sfc(run_id: str, step_id: str, sfc: Dict[str, Any]) -> None:
    span = trace.get_current_span()
    # Do not include raw PII or secrets; assume upstream redaction.
    redacted = {
        "failed_step": sfc.get("failed_step"),
        "error_type": sfc.get("error_type"),
        "error_message": sfc.get("error_message"),
    }
    span.add_event(
        name="web.agent.sfc",
        attributes={
            "agent.run.id": run_id,
            "agent.step.id": step_id,
            "sfc": redacted,
        },
    )


def event_skill_used(run_id: str, step_id: str, skill_id: str, version: int) -> None:
    span = trace.get_current_span()
    span.add_event(
        name="web.agent.skill.used",
        attributes={
            "agent.run.id": run_id,
            "agent.step.id": step_id,
            "skill.id": skill_id,
            "skill.version": version,
        },
    )


def event_guardrail(run_id: str, kind: str, decision: str, reason: str) -> None:
    span = trace.get_current_span()
    span.add_event(
        name="web.agent.guardrail",
        attributes={
            "agent.run.id": run_id,
            "guardrail.kind": kind,
            "guardrail.decision": decision,
            "guardrail.reason": reason,
        },
    )


def _safe_args(args: Dict[str, Any]) -> Dict[str, Any]:
    # remove secrets
    redacted = {}
    for k, v in (args or {}).items():
        if any(token in k.lower() for token in ("password", "secret", "token")):
            redacted[k] = "***"
        else:
            redacted[k] = v
    return _truncate(redacted)


def _truncate(obj: Any, limit: int = 2048) -> Any:
    try:
        s = str(obj)
        if len(s) > limit:
            return s[:limit] + "…"
        return obj
    except Exception:
        return "<unserializable>"

