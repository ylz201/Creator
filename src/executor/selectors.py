from __future__ import annotations

from typing import Dict, List


def resolve_locator(locator: Dict) -> List[Dict]:
    """
    Produce a prioritized list of concrete locators to try for a semantic locator.
    Priority order:
      1) a11y role+name
      2) data-testid contains normalized name
      3) aria-label equals/contains name
      4) text equals/contains
    For already-concrete locators (css/xpath), returns as-is.
    """
    kind = locator.get("kind")
    if kind in ("css", "xpath"):
        return [locator]

    name = (locator.get("name") or locator.get("text") or "").strip()
    role = locator.get("role")
    out: List[Dict] = []

    if role and name:
        out.append({"kind": "a11y", "role": role, "name": name})

    if name:
        token = name.lower().replace(" ", "")
        out.append({"kind": "css", "css": f"[data-testid*=\"{token}\" i]"})
        out.append({"kind": "css", "css": f"[aria-label=\"{css_escape(name)}\"]"})
        out.append({"kind": "css", "css": f"[aria-label*=\"{css_escape(name)}\" i]"})
        out.append({"kind": "a11y", "role": role or "*", "name": name})

    return out or [locator]


def css_escape(s: str) -> str:
    # Minimal escape for quotes
    return s.replace("\\", "\\\\").replace('"', '\\"')

