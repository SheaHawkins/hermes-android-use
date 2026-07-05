"""LLM-facing tool schemas for the android-use plugin.

Every action tool returns JSON containing ``screen`` — the fresh
accessibility tree after the action — so the agent always observes the
result of each step before choosing the next one.
"""

_IDX = {
    "type": "integer",
    "description": "Element index [n] from the most recent screen observation.",
}

_SCREEN_NOTE = (
    " Returns the updated screen: an indexed accessibility-tree element list; "
    "use those [n] indices for the next action."
)

CLICK = {
    "name": "click",
    "description": "Tap the center of an on-screen element by its index." + _SCREEN_NOTE,
    "parameters": {
        "type": "object",
        "properties": {"idx": _IDX},
        "required": ["idx"],
    },
}

LONG_PRESS = {
    "name": "long_press",
    "description": "Long-press (hold ~600ms) an element by its index, e.g. to open context menus or select items." + _SCREEN_NOTE,
    "parameters": {
        "type": "object",
        "properties": {"idx": _IDX},
        "required": ["idx"],
    },
}

SET_TEXT = {
    "name": "set_text",
    "description": (
        "Focus a text field by index, clear it (best effort), and type the given text. "
        "Use on elements marked 'editable'. ASCII text only — the Android input "
        "command cannot type most non-ASCII characters." + _SCREEN_NOTE
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "idx": _IDX,
            "text": {"type": "string", "description": "Text the field should contain."},
        },
        "required": ["idx", "text"],
    },
}

SCROLL = {
    "name": "scroll",
    "description": (
        "Scroll the screen or a specific scrollable element. Direction is where you "
        "want to see more content: 'down' reveals content below (finger swipes up), "
        "'up' reveals content above, 'left'/'right' likewise." + _SCREEN_NOTE
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "dir": {
                "type": "string",
                "enum": ["up", "down", "left", "right"],
                "description": "Direction to reveal more content in.",
            },
            "idx": {
                "type": "integer",
                "description": "Optional: index of a 'scrollable' element to scroll within. Omit to scroll the whole screen.",
            },
        },
        "required": ["dir"],
    },
}

GESTURE = {
    "name": "gesture",
    "description": (
        "Perform a custom touch gesture along a path of screen coordinates, e.g. "
        "drag-and-drop, unlock patterns, sliders, or precise swipes. Two points do a "
        "swipe; more points are traced as one continuous drag." + _SCREEN_NOTE
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "path": {
                "type": "array",
                "description": "List of [x, y] pixel coordinates, in order. At least 2 points.",
                "items": {
                    "type": "array",
                    "items": {"type": "integer"},
                    "minItems": 2,
                    "maxItems": 2,
                },
                "minItems": 2,
            },
            "duration_ms": {
                "type": "integer",
                "description": "Total gesture duration in milliseconds (default 300).",
            },
        },
        "required": ["path"],
    },
}

BACK = {
    "name": "back",
    "description": "Press the Android Back button." + _SCREEN_NOTE,
    "parameters": {"type": "object", "properties": {}},
}

HOME = {
    "name": "home",
    "description": "Press the Android Home button (go to the launcher)." + _SCREEN_NOTE,
    "parameters": {"type": "object", "properties": {}},
}

RECENTS = {
    "name": "recents",
    "description": "Open the Android Recents / app-switcher screen." + _SCREEN_NOTE,
    "parameters": {"type": "object", "properties": {}},
}

OPEN_APP = {
    "name": "open_app",
    "description": (
        "Launch an app by package name, e.g. 'com.android.settings'. If the package "
        "is not installed, returns close package-name matches to pick from." + _SCREEN_NOTE
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "pkg": {"type": "string", "description": "Android package name to launch."},
        },
        "required": ["pkg"],
    },
}

WAIT = {
    "name": "wait",
    "description": (
        "Wait for the UI to settle (loading, animations, transitions), then re-observe "
        "the screen. Also useful as a pure observation step with a short duration."
        + _SCREEN_NOTE
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "seconds": {
                "type": "number",
                "description": "Seconds to wait, 0-30 (default 1).",
            },
        },
    },
}

DONE = {
    "name": "done",
    "description": (
        "Declare the Android task finished. Call exactly once, when the goal is "
        "achieved or impossible, with the final answer or outcome summary."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "answer": {
                "type": "string",
                "description": "Final answer / outcome of the task for the user.",
            },
        },
        "required": ["answer"],
    },
}

ALL = [
    CLICK,
    LONG_PRESS,
    SET_TEXT,
    SCROLL,
    GESTURE,
    BACK,
    HOME,
    RECENTS,
    OPEN_APP,
    WAIT,
    DONE,
]
