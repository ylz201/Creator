# SFC Routing Rules

Purpose: ensure Planner receives consistent error semantics and knows how to replan without ad-hoc browsing.

## SFC Envelope

```json
{
  "failed_step": {"id": "...", "action": "...", "skill_ref": {"id": "skill.hotlist.tt_official", "version": 4}},
  "error_type": "SecurityCheckDetected",
  "error_message": "TikTok shop presented a puzzle challenge",
  "environment_snapshot": {
    "dom_snapshot": "...",
    "screenshot_b64": "...",
    "last_network_log": [...]
  },
  "annotations": {
    "blocked_skill": "skill.hotlist.tt_official",
    "requires_red_team": false
  }
}
```

ExecutionAgent must populate `annotations.blocked_skill` whenever `error_type` ∈ {`SecurityCheckDetected`, `TooMany403`}. Planner converts this into the predicate `security_blocked(skill_id)` in the HTN state.

## Error → Action Matrix

| error_type            | Execution action                                     | Planner update                                                |
|-----------------------|------------------------------------------------------|----------------------------------------------------------------|
| `SecurityCheckDetected` | Stop current branch; emit blocked_skill annotation. | Set `security_blocked(skill_id)` and choose partner/cached method in `collect_hot_products` |
| `LocatorNotFound`     | Attempt self-heal once, include proposed locator.    | Accept new locator if confidence > threshold, else trigger skill maintenance |
| `Timeout`             | Include observed wait + DOM evidence.                | Increase wait budget once; if repeated mark skill unhealthy and consider fallback |
| `ENTRY_NOT_AVAILABLE` | Pass through from Planner when skills absent.        | Human operator or offline data ingestion required |
| `NetworkError`        | Attach network log; mark `transient=true`.           | Planner may retry same step after exponential backoff |

## Predicate Injection

ExecutionAgent can optionally emit `annotations.predicates` to suggest state updates, e.g.:

```json
{
  "annotations": {
    "predicates": [
      {"name": "security_blocked", "args": ["skill.hotlist.tt_official"]}
    ]
  }
}
```

Planner merges these into the HTN working memory before the next solve cycle, ensuring deterministic fallback selection.

