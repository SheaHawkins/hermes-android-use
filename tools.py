"""Tool handlers for the android-use plugin.

Contract (per Hermes plugin guide): ``handler(args: dict, **kwargs) -> str``,
always returns a JSON string, never raises.

Every action ends with a fresh observation of the accessibility tree
(after a short settle delay), so the agent loop is: act -> observe the
returned ``screen`` -> pick the next action by element index.
"""

from __future__ import annotations

import difflib
import json
import os
import time
from typing import Any, Dict, List, Optional

try:  # loaded as a package by Hermes plugin discovery
    from . import adb, uitree
except ImportError:  # loaded flat (tests, direct import)
    import adb
    import uitree

KEY_BACK = 4
KEY_HOME = 3
KEY_APP_SWITCH = 187
KEY_DEL = 67
KEY_CTRL_LEFT = 113
KEY_A = 29

# Most recent observation; action tools resolve element indices against it.
_STATE: Dict[str, Any] = {
    "screen": None,        # uitree.Screen of the last observation
    "observations": 0,
    "active": False,       # an android task is in flight (drives pre_llm_call injection)
    "last_answer": None,
    # Rendered tree most recently shown to the agent (via a tool result or
    # hook injection). The pre_llm_call hook skips injection when the screen
    # is unchanged, so the loop stays fresh without paying tokens twice.
    "last_delivered_render": None,
}


def _settle_seconds() -> float:
    try:
        return max(0.0, float(os.environ.get("HERMES_ANDROID_SETTLE_MS", "800")) / 1000.0)
    except ValueError:
        return 0.8


def observe(settle: Optional[float] = None) -> uitree.Screen:
    """Sleep for the settle delay, then capture and cache the current screen."""
    time.sleep(_settle_seconds() if settle is None else settle)
    width, height = adb.screen_size()
    pkg, activity = adb.foreground_app()
    screen = uitree.parse_screen(adb.dump_ui_xml(), width, height, activity=activity)
    if pkg and not screen.package:
        screen.package = pkg
    _STATE["screen"] = screen
    _STATE["observations"] += 1
    return screen


def _ok(action: str, **extra: Any) -> str:
    _STATE["active"] = True  # an android action ran -> task in flight
    payload: Dict[str, Any] = {"ok": True, "action": action}
    payload.update(extra)
    try:
        rendered = observe().render()
        payload["screen"] = rendered
        _STATE["last_delivered_render"] = rendered
    except Exception as e:  # action succeeded but observation failed
        payload["screen_error"] = str(e)
    return json.dumps(payload)


def _err(action: str, message: str, **extra: Any) -> str:
    payload: Dict[str, Any] = {"ok": False, "action": action, "error": message}
    payload.update(extra)
    return json.dumps(payload)


def _element(idx: Any) -> uitree.Element:
    screen: Optional[uitree.Screen] = _STATE.get("screen")
    if screen is None:
        # No observation yet — take one so the index space exists.
        screen = observe(settle=0)
    idx = int(idx)
    if not 0 <= idx < len(screen.elements):
        raise IndexError(
            f"element idx {idx} not on the current screen "
            f"(valid: 0-{len(screen.elements) - 1 if screen.elements else 'none'}). "
            "The UI may have changed; use the screen returned by this call."
        )
    return screen.elements[idx]


# ---------------------------------------------------------------- actions

def click(args: dict, **kwargs) -> str:
    try:
        el = _element(args.get("idx"))
        cx, cy = el.center
        adb.shell(f"input tap {cx} {cy}")
        return _ok("click", idx=el.index, target=el.simple_class, at=[cx, cy])
    except Exception as e:
        return _err("click", str(e))


def long_press(args: dict, **kwargs) -> str:
    try:
        el = _element(args.get("idx"))
        cx, cy = el.center
        adb.shell(f"input swipe {cx} {cy} {cx} {cy} 650")
        return _ok("long_press", idx=el.index, target=el.simple_class, at=[cx, cy])
    except Exception as e:
        return _err("long_press", str(e))


def set_text(args: dict, **kwargs) -> str:
    try:
        el = _element(args.get("idx"))
        text = str(args.get("text", ""))
        cx, cy = el.center
        adb.shell(f"input tap {cx} {cy}")
        time.sleep(0.4)
        # Best-effort clear: select-all (Ctrl+A) then delete. `keycombination`
        # needs Android 11+; on older devices we fall back to typing after
        # jumping to end (text is appended rather than replaced).
        try:
            adb.shell(f"input keycombination {KEY_CTRL_LEFT} {KEY_A}")
            adb.shell(f"input keyevent {KEY_DEL}")
        except adb.AdbError:
            adb.shell("input keyevent KEYCODE_MOVE_END")
        if text:
            adb.shell(f"input text {adb.escape_for_input_text(text)}")
        return _ok("set_text", idx=el.index, text=text)
    except Exception as e:
        return _err("set_text", str(e))


_SWIPE_VECTORS = {
    # dir = where to reveal more content; the finger moves the opposite way.
    "down": (0, -1),
    "up": (0, 1),
    "right": (-1, 0),
    "left": (1, 0),
}


def scroll(args: dict, **kwargs) -> str:
    try:
        direction = str(args.get("dir", "")).lower()
        if direction not in _SWIPE_VECTORS:
            return _err("scroll", f"dir must be one of up/down/left/right, got {direction!r}")
        if args.get("idx") is not None:
            l, t, r, b = _element(args.get("idx")).bounds
        else:
            width, height = adb.screen_size()
            l, t, r, b = 0, 0, width, height
        cx, cy = (l + r) // 2, (t + b) // 2
        dx, dy = _SWIPE_VECTORS[direction]
        # Swipe over ~60% of the region, clamped inside it with a margin.
        span_x, span_y = int((r - l) * 0.3), int((b - t) * 0.3)
        x1, y1 = cx - dx * span_x, cy - dy * span_y
        x2, y2 = cx + dx * span_x, cy + dy * span_y
        adb.shell(f"input swipe {x1} {y1} {x2} {y2} 300")
        return _ok("scroll", dir=direction, swipe=[x1, y1, x2, y2])
    except Exception as e:
        return _err("scroll", str(e))


def gesture(args: dict, **kwargs) -> str:
    try:
        path = args.get("path") or []
        points: List[List[int]] = [[int(p[0]), int(p[1])] for p in path]
        if len(points) < 2:
            return _err("gesture", "path needs at least 2 [x, y] points")
        duration = int(args.get("duration_ms") or 300)
        duration = min(max(duration, 50), 10_000)
        if len(points) == 2:
            (x1, y1), (x2, y2) = points
            adb.shell(f"input swipe {x1} {y1} {x2} {y2} {duration}")
        else:
            # Trace a continuous drag through every waypoint.
            step_delay = duration / max(len(points) - 1, 1) / 1000.0
            adb.shell(f"input motionevent DOWN {points[0][0]} {points[0][1]}")
            for x, y in points[1:]:
                time.sleep(step_delay)
                adb.shell(f"input motionevent MOVE {x} {y}")
            adb.shell(f"input motionevent UP {points[-1][0]} {points[-1][1]}")
        return _ok("gesture", points=len(points), duration_ms=duration)
    except Exception as e:
        return _err("gesture", str(e))


def back(args: dict, **kwargs) -> str:
    try:
        adb.shell(f"input keyevent {KEY_BACK}")
        return _ok("back")
    except Exception as e:
        return _err("back", str(e))


def home(args: dict, **kwargs) -> str:
    try:
        adb.shell(f"input keyevent {KEY_HOME}")
        return _ok("home")
    except Exception as e:
        return _err("home", str(e))


def recents(args: dict, **kwargs) -> str:
    try:
        adb.shell(f"input keyevent {KEY_APP_SWITCH}")
        return _ok("recents")
    except Exception as e:
        return _err("recents", str(e))


def open_app(args: dict, **kwargs) -> str:
    pkg = str(args.get("pkg", "")).strip()
    try:
        if not pkg:
            return _err("open_app", "pkg is required, e.g. 'com.android.settings'")
        out = adb.shell(
            f"monkey -p {pkg} -c android.intent.category.LAUNCHER 1 2>&1 || true"
        )
        if "No activities found" in out or "monkey aborted" in out.lower():
            return _err("open_app", f"could not launch {pkg!r}", suggestions=_similar_packages(pkg))
        return _ok("open_app", pkg=pkg)
    except Exception as e:
        return _err("open_app", str(e))


def _similar_packages(query: str, limit: int = 8) -> List[str]:
    try:
        out = adb.shell("pm list packages")
        installed = [line.split(":", 1)[-1].strip() for line in out.splitlines() if ":" in line]
        needle = query.lower().rsplit(".", 1)[-1]
        hits = [p for p in installed if needle and needle in p.lower()]
        if len(hits) < limit:
            hits += [
                p for p in difflib.get_close_matches(query, installed, n=limit, cutoff=0.5)
                if p not in hits
            ]
        return hits[:limit]
    except Exception:
        return []


def wait(args: dict, **kwargs) -> str:
    try:
        seconds = float(args.get("seconds", 1) or 0)
        seconds = min(max(seconds, 0.0), 30.0)
        _STATE["active"] = True
        screen = observe(settle=seconds)
        _STATE["last_delivered_render"] = screen.render()
        return json.dumps(
            {"ok": True, "action": "wait", "seconds": seconds, "screen": screen.render()}
        )
    except Exception as e:
        return _err("wait", str(e))


def done(args: dict, **kwargs) -> str:
    answer = str(args.get("answer", "")).strip()
    _STATE["active"] = False
    _STATE["last_answer"] = answer
    return json.dumps(
        {
            "ok": True,
            "action": "done",
            "done": True,
            "answer": answer,
            "note": "Android task marked complete; per-turn screen observation stops.",
        }
    )


HANDLERS = {
    "click": click,
    "long_press": long_press,
    "set_text": set_text,
    "scroll": scroll,
    "gesture": gesture,
    "back": back,
    "home": home,
    "recents": recents,
    "open_app": open_app,
    "wait": wait,
    "done": done,
}
