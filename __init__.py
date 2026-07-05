"""android-use — Hermes plugin for driving an Android device/emulator.

Observation comes from the Android accessibility hierarchy (uiautomator
dump over ADB); actions are dispatched with adb input commands. Each
action tool returns the fresh accessibility tree, and a ``pre_llm_call``
hook injects the current screen at the start of a turn while a task is
active — together forming the observe -> act loop.
"""

from __future__ import annotations

try:  # loaded as a package by Hermes plugin discovery
    from . import adb, schemas, tools
except ImportError:  # loaded flat (tests, direct import)
    import adb
    import schemas
    import tools

TOOLSET = "android"


def _pre_llm_call(payload=None, **kwargs):
    """Inject the current screen each turn while an Android task is active.

    Skips injection when the screen is unchanged from what the agent last
    saw (in a tool result or a previous injection), so fresh state costs
    tokens only when there is fresh state. Fails silent: a disconnected
    device must not break unrelated conversations.
    """
    if not tools._STATE.get("active"):
        return None
    try:
        rendered = tools.observe(settle=0).render()
    except Exception:
        return None
    if rendered == tools._STATE.get("last_delivered_render"):
        return None
    tools._STATE["last_delivered_render"] = rendered
    return {"context": f"[android-use] Current screen (accessibility tree):\n{rendered}"}


def _handle_android_command(raw_args: str) -> str:
    """/android — show device connection and current foreground screen."""
    try:
        devs = adb.devices()
    except adb.AdbError as e:
        return f"android-use: {e}"
    if not devs:
        return "android-use: no devices found (adb devices is empty). Connect a device/emulator with USB debugging."
    lines = ["android-use devices:"]
    lines += [f"  {serial}  [{state}]" for serial, state in devs]
    try:
        screen = tools.observe(settle=0)
        lines.append("")
        lines.append(screen.render())
    except Exception as e:
        lines.append(f"  (could not observe screen: {e})")
    return "\n".join(lines)


def register(ctx):
    for schema in schemas.ALL:
        name = schema["name"]
        ctx.register_tool(
            name=name,
            toolset=TOOLSET,
            schema=schema,
            handler=tools.HANDLERS[name],
            description=schema["description"],
        )
    ctx.register_hook("pre_llm_call", _pre_llm_call)
    ctx.register_command(
        "android",
        handler=_handle_android_command,
        description="Show connected Android devices and the current screen",
    )
