OpenTelemetry Events and Spans Specification (Draft)

Scope
- Cover core spans and events for runs, steps, skills, guardrails, and SFC reporting.
- Enforce redaction of secrets/PII and limit payload sizes.

Spans
- web.agent.run
  - Attributes: agent.run.id
- web.agent.step
  - Attributes: agent.run.id, agent.step.id, plan.action

Events
- web.agent.step.start
  - Attributes: agent.run.id, agent.step.id, plan.action, plan.args (redacted)
- web.agent.step.end
  - Attributes: agent.run.id, agent.step.id, outcome, result (truncated)
- web.agent.sfc
  - Attributes: agent.run.id, agent.step.id, sfc (failed_step id/action/args, error_type, error_message)
- web.agent.skill.used
  - Attributes: agent.run.id, agent.step.id, skill.id, skill.version
- web.agent.guardrail
  - Attributes: agent.run.id, guardrail.kind, guardrail.decision, guardrail.reason

Attribute Naming
- Use dot-separated keys. Examples: plan.action, skill.id, error.type.
- Do not include raw DOM or screenshots inline; store references if needed.

Privacy and Safety
- Redact secrets (password/secret/token) in all args and results.
- Truncate large fields to <= 2KB for events.
- Avoid PII (names, emails) in attributes; prefer hashed/opaque ids.

Metrics (optional follow-up)
- task_success_rate, step_retry_count, self_heal_success_rate, mttr_seconds.

Export
- OTLP/gRPC (endpoint via OTEL_EXPORTER_OTLP_ENDPOINT), insecure=true for dev.

