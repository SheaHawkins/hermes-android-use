# hermes-android-use

A [Hermes](https://github.com/NousResearch/hermes-agent) plugin that lets the
agent drive an Android device or emulator through the **Android accessibility
tree**: observe the screen as an indexed element list, act with taps, text,
scrolls and gestures, observe again — an observe → act loop until `done`.

Observation uses `uiautomator dump` over ADB, which serializes the
`AccessibilityNodeInfo` hierarchy — the same tree a screen reader sees. No
on-device app, root, or special permission is needed beyond USB debugging.

## Install

```bash
# Prereqs: adb (Android platform-tools) on PATH, a device/emulator with USB debugging
hermes plugins install SheaHawkins/hermes-android-use
hermes plugins enable android-use
```

Check the connection from a session with `/android`.

## Tools (toolset `android`)

| Tool | Does |
|---|---|
| `click(idx)` | Tap the center of element `[idx]` |
| `long_press(idx)` | Hold ~650 ms on element `[idx]` |
| `set_text(idx, text)` | Focus a field, clear it (best effort), type text |
| `scroll(dir, idx?)` | Reveal more content in `dir` (`up/down/left/right`), whole screen or inside a `scrollable` element |
| `gesture(path, duration_ms?)` | Swipe (2 points) or continuous drag (N points) along pixel coordinates |
| `back` / `home` / `recents` | Android navigation keys |
| `open_app(pkg)` | Launch by package name; suggests close matches if not installed |
| `wait(seconds?)` | Let the UI settle, then re-observe (also a pure observation step) |
| `done(answer)` | Declare the task finished with a final answer |

## The observe → act loop

Every action tool waits for the UI to settle (`HERMES_ANDROID_SETTLE_MS`,
default 800), re-dumps the accessibility tree, and returns it in the tool
result:

```
App: com.android.settings (com.android.settings/.Settings) | screen 1080x2400
[0] EditText "Search settings" id=search_edit clickable editable (540,192)
[1] RecyclerView id=main_list scrollable (540,1332)
  [2] LinearLayout clickable (540,372)
    [3] TextView "Network & internet" (434,324)
  [4] Switch desc='Airplane mode' id=switch_widget clickable unchecked (966,804)
```

Only actionable nodes (clickable, long-clickable, checkable, scrollable,
editable) and informative ones (text / content-desc) are kept, capped at 300.
Indices are valid for the **most recent** observation; acting on a stale index
returns an error plus instructions to use the fresh tree.

A `pre_llm_call` hook additionally injects the current screen at the start of
each turn while a task is active (between the first android action and
`done`). It skips injection whenever the screen is unchanged from what the
agent already saw, so it only costs tokens when there is genuinely new state
(e.g. a page finished loading between actions).

## Configuration

| Env var | Meaning | Default |
|---|---|---|
| `HERMES_ANDROID_SERIAL` | Device serial (falls back to `ANDROID_SERIAL`) | adb default device |
| `HERMES_ANDROID_ADB` | Path to the adb binary | `adb` on PATH |
| `HERMES_ANDROID_SETTLE_MS` | Post-action delay before re-observing | `800` |

## Limitations (v1)

- `input text` is effectively **ASCII-only**; typing emoji/CJK needs an IME
  bridge (e.g. ADBKeyBoard) — planned as an opt-in backend.
- `uiautomator dump` cannot capture **FLAG_SECURE** screens (banking apps,
  password prompts) and occasionally fails mid-animation; tools report this
  instead of raising.
- Text clearing in `set_text` uses Ctrl+A + DEL (`input keycombination`,
  Android 11+); older devices fall back to appending at the end of the field.
- Multi-point gestures are traced as sequential `motionevent`s, so each
  waypoint carries adb round-trip latency; keep paths short.
- One device at a time per Hermes process (select with `HERMES_ANDROID_SERIAL`).

The ADB transport lives entirely in `adb.py`; an on-device
AccessibilityService backend (live tree, `dispatchGesture`, IME text entry)
can be added later without changing the tool surface.

## Development

```bash
python -m pytest tests/ -q
```

Tests run against fixture `uiautomator` dumps and a fake ADB layer — no
device required.
