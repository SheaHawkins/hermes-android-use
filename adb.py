"""Thin ADB layer for the android-use plugin.

All device I/O funnels through :func:`run` so tests (and alternative
transports, e.g. an on-device accessibility service) can swap it out by
monkeypatching ``adb.run``.

Environment:
    HERMES_ANDROID_ADB     path to the adb binary (default: "adb" on PATH)
    HERMES_ANDROID_SERIAL  device serial (falls back to ANDROID_SERIAL,
                           then adb's default single-device behavior)
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
from typing import List, Optional, Tuple


class AdbError(Exception):
    """Raised when an adb invocation fails or times out."""


def _adb_binary() -> str:
    return os.environ.get("HERMES_ANDROID_ADB", "adb")


def _serial() -> Optional[str]:
    return os.environ.get("HERMES_ANDROID_SERIAL") or os.environ.get("ANDROID_SERIAL")


def run(args: List[str], timeout: float = 20.0) -> str:
    """Run ``adb <args>`` and return stdout as text.

    Raises AdbError with a readable message on nonzero exit, missing
    binary, or timeout. Never raises anything else.
    """
    cmd = [_adb_binary()]
    serial = _serial()
    if serial:
        cmd += ["-s", serial]
    cmd += args
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout
        )
    except FileNotFoundError:
        raise AdbError(
            f"adb binary not found ({cmd[0]!r}). Install Android platform-tools "
            "or set HERMES_ANDROID_ADB to the adb path."
        )
    except subprocess.TimeoutExpired:
        raise AdbError(f"adb timed out after {timeout}s: {' '.join(args)}")
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise AdbError(f"adb {' '.join(args)} failed: {detail or f'exit {proc.returncode}'}")
    return proc.stdout


def shell(command: str, timeout: float = 20.0) -> str:
    """Run a command in the device shell and return its output."""
    return run(["shell", command], timeout=timeout)


def devices() -> List[Tuple[str, str]]:
    """Return [(serial, state), ...] from ``adb devices``."""
    out = run(["devices"])
    found = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2:
            found.append((parts[0], parts[1]))
    return found


def screen_size() -> Tuple[int, int]:
    """Return (width, height) in pixels. Prefers the override size."""
    out = shell("wm size")
    override = re.search(r"Override size:\s*(\d+)x(\d+)", out)
    physical = re.search(r"Physical size:\s*(\d+)x(\d+)", out)
    match = override or physical
    if not match:
        raise AdbError(f"could not parse screen size from: {out.strip()!r}")
    return int(match.group(1)), int(match.group(2))


def dump_ui_xml() -> str:
    """Dump the accessibility (uiautomator) hierarchy and return the XML."""
    # Dump to a file and cat it back: `uiautomator dump /dev/tty` mixes a
    # status line into the stream and misbehaves on some devices.
    out = shell("uiautomator dump /sdcard/.hermes_ui.xml && cat /sdcard/.hermes_ui.xml")
    start = out.find("<?xml")
    if start < 0:
        start = out.find("<hierarchy")
    if start < 0:
        raise AdbError(
            "uiautomator dump produced no XML (secure/FLAG_SECURE screens and "
            f"some transient states cannot be dumped): {out.strip()[:200]!r}"
        )
    return out[start:]


def foreground_app() -> Tuple[str, str]:
    """Best-effort (package, activity) of the resumed activity. Empty strings on failure."""
    try:
        out = shell("dumpsys activity activities | grep -E 'mResumedActivity|ResumedActivity' | head -1")
        match = re.search(r"([A-Za-z0-9_.]+)/(\S+?)[\s}]", out + " ")
        if match:
            pkg, activity = match.group(1), match.group(2)
            if activity.startswith("."):
                activity = pkg + activity
            return pkg, activity
    except AdbError:
        pass
    return "", ""


def escape_for_input_text(text: str) -> str:
    """Escape text for ``input text`` inside the device shell.

    ``input text`` chokes on unquoted shell metacharacters and splits on
    spaces; single-quoting handles the former and spaces become ``%s``,
    which ``input text`` decodes back to a space. (A literal ``%s`` in the
    input is a known blind spot of the input command itself.)
    """
    return shlex.quote(text.replace(" ", "%s"))
