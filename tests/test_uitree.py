import sys
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN_DIR))

import uitree  # noqa: E402

FIXTURE = (Path(__file__).parent / "fixtures" / "settings_dump.xml").read_text()


def _screen():
    return uitree.parse_screen(FIXTURE, 1080, 2400, activity="com.android.settings/.Settings")


def test_keeps_interactive_and_informative_nodes_only():
    screen = _screen()
    labels = [(el.simple_class, el.text or el.content_desc) for el in screen.elements]
    # Informative-only node (status bar clock) kept, pure containers dropped.
    assert ("TextView", "9:30 AM") in labels
    assert ("EditText", "Search settings") in labels
    assert ("Switch", "Airplane mode") in labels
    # The 4px-tall divider FrameLayout has no text and no interaction: dropped.
    assert all(cls != "FrameLayout" or text for cls, text in labels)


def test_zero_area_nodes_dropped():
    screen = _screen()
    assert all(el.content_desc != "ghost" for el in screen.elements)


def test_indices_are_dense_and_ordered():
    screen = _screen()
    assert [el.index for el in screen.elements] == list(range(len(screen.elements)))


def test_package_prefers_app_over_systemui():
    assert _screen().package == "com.android.settings"


def test_editable_detection_and_flags_render():
    screen = _screen()
    rendered = screen.render()
    edit = next(el for el in screen.elements if el.simple_class == "EditText")
    assert edit.editable and edit.clickable and edit.long_clickable
    line = rendered.splitlines()[1 + edit.index]  # header + index offset only if depths align
    assert f"[{edit.index}]" in rendered
    assert "editable" in rendered
    assert "id=search_edit" in rendered


def test_switch_renders_checkable_state_and_center():
    screen = _screen()
    switch = next(el for el in screen.elements if el.simple_class == "Switch")
    assert switch.checkable and not switch.checked
    assert switch.center == ((900 + 1032) // 2, (744 + 864) // 2)
    assert "unchecked" in screen.render()


def test_render_header_and_indentation():
    screen = _screen()
    lines = screen.render().splitlines()
    assert lines[0].startswith("App: com.android.settings")
    assert "1080x2400" in lines[0]
    # The EditText sits inside the clickable search_bar row -> deeper indent.
    bar = next(el for el in screen.elements if el.short_id == "search_bar")
    edit = next(el for el in screen.elements if el.short_id == "search_edit")
    assert edit.depth > bar.depth


def test_truncation_cap():
    many = ['<?xml version="1.0"?><hierarchy>']
    for i in range(uitree.MAX_ELEMENTS + 50):
        many.append(
            f'<node index="{i}" text="item {i}" resource-id="" class="android.widget.TextView" '
            f'package="p" content-desc="" checkable="false" checked="false" clickable="true" '
            f'enabled="true" focusable="true" focused="false" scrollable="false" '
            f'long-clickable="false" password="false" selected="false" bounds="[0,{i}][100,{i + 1}]" />'
        )
    many.append("</hierarchy>")
    screen = uitree.parse_screen("".join(many), 1080, 2400)
    assert len(screen.elements) == uitree.MAX_ELEMENTS
    assert screen.truncated
    assert "truncated" in screen.render()
