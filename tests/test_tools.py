import json
import sys
from pathlib import Path

import pytest

PLUGIN_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN_DIR))

import adb  # noqa: E402
import tools  # noqa: E402

FIXTURE = (Path(__file__).parent / "fixtures" / "settings_dump.xml").read_text()


class FakeAdb:
    """Records adb invocations; serves canned responses for reads."""

    def __init__(self):
        self.commands = []

    def run(self, args, timeout=20.0):
        self.commands.append(args)
        joined = " ".join(args)
        if args[0] == "shell":
            cmd = args[1]
            if cmd.startswith("uiautomator dump"):
                return FIXTURE
            if cmd == "wm size":
                return "Physical size: 1080x2400\n"
            if cmd.startswith("dumpsys activity"):
                return "  mResumedActivity: ActivityRecord{x u0 com.android.settings/.Settings t7}\n"
            if cmd == "pm list packages":
                return "package:com.android.settings\npackage:com.google.android.gm\npackage:com.spotify.music\n"
            if cmd.startswith("monkey -p com.bad.pkg"):
                return "** No activities found to run, monkey aborted.\n"
            if cmd.startswith("monkey"):
                return "Events injected: 1\n"
            return ""
        if args == ["devices"]:
            return "List of devices attached\nemulator-5554\tdevice\n"
        raise AssertionError(f"unexpected adb call: {joined}")

    def shell_commands(self):
        return [a[1] for a in self.commands if a[0] == "shell"]


@pytest.fixture()
def fake(monkeypatch):
    fake = FakeAdb()
    monkeypatch.setattr(adb, "run", fake.run)
    monkeypatch.setenv("HERMES_ANDROID_SETTLE_MS", "0")
    tools._STATE.update(
        {"screen": None, "observations": 0, "active": False,
         "last_answer": None, "last_delivered_render": None}
    )
    return fake


def _observe_first(fake):
    return tools.observe(settle=0)


def test_click_taps_element_center(fake):
    _observe_first(fake)
    switch_idx = next(
        el.index for el in tools._STATE["screen"].elements if el.simple_class == "Switch"
    )
    result = json.loads(tools.click({"idx": switch_idx}))
    assert result["ok"] is True
    assert "input tap 966 804" in fake.shell_commands()
    assert result["screen"].startswith("App: com.android.settings")
    assert tools._STATE["active"] is True


def test_click_stale_index_errors_without_tapping(fake):
    _observe_first(fake)
    result = json.loads(tools.click({"idx": 999}))
    assert result["ok"] is False
    assert "999" in result["error"]
    assert not any(c.startswith("input tap") for c in fake.shell_commands())


def test_long_press_uses_zero_distance_swipe(fake):
    _observe_first(fake)
    result = json.loads(tools.long_press({"idx": 0}))
    assert result["ok"] is True
    swipes = [c for c in fake.shell_commands() if c.startswith("input swipe")]
    parts = swipes[0].split()
    assert parts[2:4] == parts[4:6]  # same start and end point
    assert parts[6] == "650"


def test_set_text_taps_clears_and_types(fake):
    _observe_first(fake)
    edit_idx = next(
        el.index for el in tools._STATE["screen"].elements if el.editable
    )
    result = json.loads(tools.set_text({"idx": edit_idx, "text": "hello world"}))
    assert result["ok"] is True
    cmds = fake.shell_commands()
    assert any(c.startswith("input tap") for c in cmds)
    assert f"input keycombination {tools.KEY_CTRL_LEFT} {tools.KEY_A}" in cmds
    assert f"input keyevent {tools.KEY_DEL}" in cmds
    assert "input text hello%sworld" in cmds


def test_scroll_down_swipes_up_within_screen(fake):
    result = json.loads(tools.scroll({"dir": "down"}))
    assert result["ok"] is True
    x1, y1, x2, y2 = result["swipe"]
    assert x1 == x2 == 540
    assert y1 > y2  # finger moves up to reveal content below


def test_scroll_within_element_bounds(fake):
    _observe_first(fake)
    scrollable_idx = next(
        el.index for el in tools._STATE["screen"].elements if el.scrollable
    )
    result = json.loads(tools.scroll({"dir": "down", "idx": scrollable_idx}))
    x1, y1, x2, y2 = result["swipe"]
    el = tools._STATE["screen"]  # screen refreshed; bounds from fixture are stable
    assert 264 <= y2 < y1 <= 2400


def test_scroll_rejects_bad_direction(fake):
    result = json.loads(tools.scroll({"dir": "sideways"}))
    assert result["ok"] is False


def test_gesture_two_points_is_swipe(fake):
    result = json.loads(tools.gesture({"path": [[100, 200], [300, 400]], "duration_ms": 500}))
    assert result["ok"] is True
    assert "input swipe 100 200 300 400 500" in fake.shell_commands()


def test_gesture_multipoint_traces_motionevents(fake):
    result = json.loads(tools.gesture({"path": [[0, 0], [50, 50], [100, 0]], "duration_ms": 100}))
    assert result["ok"] is True
    cmds = [c for c in fake.shell_commands() if c.startswith("input motionevent")]
    assert cmds[0] == "input motionevent DOWN 0 0"
    assert cmds[-1] == "input motionevent UP 100 0"
    assert "input motionevent MOVE 50 50" in cmds


def test_nav_keys(fake):
    for handler, key in ((tools.back, 4), (tools.home, 3), (tools.recents, 187)):
        assert json.loads(handler({}))["ok"] is True
        assert f"input keyevent {key}" in fake.shell_commands()


def test_open_app_success(fake):
    result = json.loads(tools.open_app({"pkg": "com.android.settings"}))
    assert result["ok"] is True


def test_open_app_unknown_package_suggests_matches(fake):
    result = json.loads(tools.open_app({"pkg": "com.bad.pkg"}))
    assert result["ok"] is False
    assert isinstance(result["suggestions"], list)


def test_wait_observes_and_activates(fake):
    result = json.loads(tools.wait({"seconds": 0}))
    assert result["ok"] is True
    assert result["screen"].startswith("App: com.android.settings")
    assert tools._STATE["active"] is True


def test_done_deactivates_and_returns_answer(fake):
    tools._STATE["active"] = True
    result = json.loads(tools.done({"answer": "Airplane mode is off"}))
    assert result["done"] is True
    assert result["answer"] == "Airplane mode is off"
    assert tools._STATE["active"] is False


def test_handlers_never_raise_without_device(fake, monkeypatch):
    def broken(args, timeout=20.0):
        raise adb.AdbError("device offline")

    monkeypatch.setattr(adb, "run", broken)
    for name, handler in tools.HANDLERS.items():
        result = json.loads(handler({"idx": 0, "text": "x", "dir": "down",
                                     "path": [[0, 0], [1, 1]], "pkg": "p",
                                     "seconds": 0, "answer": "a"}))
        assert isinstance(result, dict), name


def test_escape_for_input_text():
    # Spaces become %s (input text decodes them back to spaces).
    assert adb.escape_for_input_text("hello world") == "hello%sworld"
    # Shell metacharacters get quoted for the device shell.
    assert adb.escape_for_input_text("a&b|c") == "'a&b|c'"
    assert adb.escape_for_input_text("it's") == '\'it\'"\'"\'s\''
