"""Parse the Android accessibility hierarchy (uiautomator XML) into a
compact, indexed element list the LLM can act on.

Only nodes an agent can meaningfully use are kept: interactive ones
(clickable, long-clickable, checkable, scrollable, editable) and
informative ones (non-empty text or content-desc). Each kept node gets a
stable index for the current observation; action tools resolve indices
against the element list cached from the most recent observation.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

_BOUNDS_RE = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")

MAX_ELEMENTS = 300
MAX_LABEL_LEN = 80


@dataclass
class Element:
    index: int
    depth: int
    class_name: str
    text: str
    content_desc: str
    resource_id: str
    package: str
    bounds: Tuple[int, int, int, int]
    clickable: bool = False
    long_clickable: bool = False
    checkable: bool = False
    checked: bool = False
    scrollable: bool = False
    editable: bool = False
    enabled: bool = True
    focused: bool = False
    selected: bool = False

    @property
    def center(self) -> Tuple[int, int]:
        l, t, r, b = self.bounds
        return (l + r) // 2, (t + b) // 2

    @property
    def simple_class(self) -> str:
        return self.class_name.rsplit(".", 1)[-1] or "View"

    @property
    def short_id(self) -> str:
        return self.resource_id.split("/", 1)[-1] if self.resource_id else ""


@dataclass
class Screen:
    package: str
    activity: str
    width: int
    height: int
    elements: List[Element] = field(default_factory=list)
    truncated: bool = False

    def render(self) -> str:
        header = f"App: {self.package or '?'}"
        if self.activity:
            header += f" ({self.activity})"
        header += f" | screen {self.width}x{self.height}"
        if not self.elements:
            return header + "\n(no accessible elements on screen)"
        lines = [header]
        for el in self.elements:
            lines.append("  " * el.depth + _render_element(el))
        if self.truncated:
            lines.append(f"... truncated at {MAX_ELEMENTS} elements; scroll to reveal more")
        return "\n".join(lines)


def _truncate(s: str) -> str:
    s = s.replace("\n", " ").strip()
    return s if len(s) <= MAX_LABEL_LEN else s[: MAX_LABEL_LEN - 1] + "…"


def _render_element(el: Element) -> str:
    parts = [f"[{el.index}]", el.simple_class]
    if el.text:
        parts.append(f'"{_truncate(el.text)}"')
    if el.content_desc and el.content_desc != el.text:
        parts.append(f"desc={_truncate(el.content_desc)!r}")
    if el.short_id:
        parts.append(f"id={el.short_id}")
    flags = []
    if el.clickable:
        flags.append("clickable")
    if el.long_clickable:
        flags.append("long-press")
    if el.editable:
        flags.append("editable")
    if el.checkable:
        flags.append("checked" if el.checked else "unchecked")
    if el.scrollable:
        flags.append("scrollable")
    if el.focused:
        flags.append("focused")
    if el.selected:
        flags.append("selected")
    if not el.enabled:
        flags.append("disabled")
    parts.extend(flags)
    cx, cy = el.center
    parts.append(f"({cx},{cy})")
    return " ".join(parts)


def _attr_bool(node: ET.Element, name: str) -> bool:
    return node.get(name, "false") == "true"


def _parse_bounds(raw: str) -> Optional[Tuple[int, int, int, int]]:
    m = _BOUNDS_RE.match(raw or "")
    if not m:
        return None
    l, t, r, b = (int(g) for g in m.groups())
    if r <= l or b <= t:
        return None
    return l, t, r, b


def _is_editable(node: ET.Element) -> bool:
    cls = node.get("class", "")
    return "EditText" in cls or "AutoComplete" in cls or _attr_bool(node, "password")


def _is_interesting(node: ET.Element) -> bool:
    if node.tag != "node":
        return False
    if (
        _attr_bool(node, "clickable")
        or _attr_bool(node, "long-clickable")
        or _attr_bool(node, "checkable")
        or _attr_bool(node, "scrollable")
        or _is_editable(node)
    ):
        return True
    return bool(node.get("text", "").strip() or node.get("content-desc", "").strip())


def parse_screen(xml: str, width: int, height: int, activity: str = "") -> Screen:
    """Parse a uiautomator dump into a Screen with an indexed element list."""
    root = ET.fromstring(xml)
    elements: List[Element] = []
    truncated = False
    package = ""

    def walk(node: ET.Element, depth: int) -> None:
        nonlocal truncated, package
        for child in node:
            if child.tag != "node":
                walk(child, depth)
                continue
            if not package and child.get("package"):
                package = child.get("package", "")
            keep = False
            bounds = _parse_bounds(child.get("bounds", ""))
            if bounds and _is_interesting(child):
                if len(elements) >= MAX_ELEMENTS:
                    truncated = True
                else:
                    elements.append(
                        Element(
                            index=len(elements),
                            depth=depth,
                            class_name=child.get("class", ""),
                            text=child.get("text", ""),
                            content_desc=child.get("content-desc", ""),
                            resource_id=child.get("resource-id", ""),
                            package=child.get("package", ""),
                            bounds=bounds,
                            clickable=_attr_bool(child, "clickable"),
                            long_clickable=_attr_bool(child, "long-clickable"),
                            checkable=_attr_bool(child, "checkable"),
                            checked=_attr_bool(child, "checked"),
                            scrollable=_attr_bool(child, "scrollable"),
                            editable=_is_editable(child),
                            enabled=_attr_bool(child, "enabled"),
                            focused=_attr_bool(child, "focused"),
                            selected=_attr_bool(child, "selected"),
                        )
                    )
                    keep = True
            walk(child, depth + 1 if keep else depth)

    walk(root, 0)
    # Prefer the package of the topmost app window over system UI chrome.
    for el in elements:
        if el.package and el.package not in ("com.android.systemui",):
            package = el.package
            break
    return Screen(
        package=package,
        activity=activity,
        width=width,
        height=height,
        elements=elements,
        truncated=truncated,
    )
