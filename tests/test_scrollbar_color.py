"""The shell script and terminal command share one validated appearance preference."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from freehand import meter, scrollbar, session, style, tui
from pty_driver import Pty, environment
from repl_driver import wait_until


def test_scrollbar_color_script_saves_a_custom_color_and_rejects_invalid_input(tmp_path):
    script = Path(__file__).resolve().parents[1] / "scripts" / "freehand-scrollbar-color"

    def run(value):
        return subprocess.run([sys.executable, str(script), value], cwd=tmp_path, capture_output=True, text=True)

    session.save_setting("theme", "dark")
    result = run("12abCD")
    assert result.returncode == 0 and "#12ABCD" in result.stdout
    assert session.read_settings() == {"theme": "dark", "scrollbar_color": "#12ABCD"}
    help_text = run("--help").stdout
    bad = run("#123")
    assert bad.returncode == 2 and "six-digit hex color" in bad.stderr
    for name in ("default", *scrollbar.PRESETS):
        assert name in help_text and name in bad.stderr
    assert session.read_settings()["scrollbar_color"] == "#12ABCD"


@pytest.mark.parametrize("name, color", [
    ("default", "#22C3F3"), ("cyan", "#22C3F3"), ("lightblue", "#87AFFF"), ("skyblue", "#5F87FF"),
    ("blue", "#5F5FFF"), ("purple", "#AF87FF"),
])
def test_scrollbar_presets_save_hex_codes(name, color):
    assert scrollbar.set_color(name) == color
    assert session.read_settings()["scrollbar_color"] == color


def test_scrollbar_presets_match_the_logo_spectrum():
    names = ("yellow", "orange", "red", "pink", "magenta", "violet", "royalblue", "cyan")
    assert tuple(scrollbar.PRESETS) == (
        "cyan", "lightblue", "skyblue", "royalblue", "blue", "violet", "purple", "magenta",
        "pink", "red", "orange", "yellow",
    )
    assert [scrollbar.parse_color(name) for name in names] == meter.spectrum(style.PALETTES["dark"])


def test_scrollbar_color_script_offers_cyan_when_enter_is_pressed(monkeypatch, capsys):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: "")
    assert scrollbar.main([]) == 0
    assert "#22C3F3" in capsys.readouterr().out
    assert session.read_settings()["scrollbar_color"] == "#22C3F3"


def test_scrollbar_picker_applies_a_preset_and_custom_color_and_can_cancel(tmp_path, isolated_home):
    session.set_trust(tmp_path, True)
    session.save_setting("auth", "none")
    session.save_setting("api_base", "http://127.0.0.1:1")
    session.save_setting("theme", "dark")
    env = environment(tmp_path, isolated_home, PROMPT_TOOLKIT_COLOR_DEPTH="DEPTH_24_BIT")
    term = Pty([], tmp_path, env, cols=80, rows=20)
    try:
        term.wait_for("Ask anything")
        term.send("/help\r")
        term.wait_for("ctrl+o")
        wait_until(lambda: "38;2;24;136;170" in term.raw, what="the default cyan thumb at 70% opacity")
        assert "scrollbar_color" not in session.read_settings()

        def pick_from(current):
            before = len(term.text)
            term.send("/scrollbar\r")
            wait_until(lambda: "↑↓ move" in term.text[before:] and f"❯ ██ {current}" in term.text[before:],
                       timeout=5, what=f"{current} highlighted in the picker")
            return term.text[before:]

        picker = pick_from("cyan")
        assert "██ teal" not in picker
        visible = list(scrollbar.PRESETS)[:tui.PICKER_ROWS]
        positions = [picker.index(f"██ {name}") for name in visible]
        assert positions == sorted(positions) and "#22C3F3 · default · current" in picker
        start = len(term.raw)
        term.send("\x1b[B" * visible.index("royalblue") + "\r")
        wait_until(lambda: "38;2;41;84;178" in term.raw[start:], what="the live royalblue thumb")
        assert session.read_settings()["scrollbar_color"] == "#3A78FF"
        pick_from("royalblue")
        term.send("\x1b[B" * (len(scrollbar.PRESETS) - visible.index("royalblue")) + "\r")
        term.wait_for("Enter a six-digit RGB hex code")
        start = len(term.raw)
        term.send("#123456\r")
        wait_until(lambda: "38;2;13;36;60" in term.raw[start:], what="the live custom thumb color")
        assert session.read_settings()["scrollbar_color"] == "#123456"
        pick_from("Custom hex code")
        start = len(term.raw)
        term.send("\x1b")
        wait_until(lambda: "Ask anything" in term.raw[start:], what="the draft after cancelling the picker")
        assert session.read_settings()["scrollbar_color"] == "#123456"
        picker = pick_from("Custom hex code")
        row = "Idle opacity (70% default)"
        assert picker.index("Custom hex code") < picker.index(row) < picker.index("Active opacity (100% default)") < picker.index("Disable scrollbar")
        term.send("\x1b[B\r")
        term.wait_for("Scrollbar idle opacity")
        start = len(term.raw)
        term.send("100%\r")
        wait_until(lambda: "38;2;18;52;86" in term.raw[start:], what="the fully opaque custom thumb")
        assert session.read_settings()["scrollbar_idle_opacity"] == 100
        assert "100% · current" in pick_from("Custom hex code")
        term.send("\x1b[B" * 2 + "\r")
        term.wait_for("Scrollbar active opacity")
        term.send("45%\r")
        wait_until(lambda: session.read_settings().get("scrollbar_active_opacity") == 45, what="saved active opacity")
        assert "45% · current" in pick_from("Custom hex code")
        term.send("\x1b[B" * 3 + "\r")
        term.wait_for("Scrollbar disabled")
        assert session.read_settings()["scrollbar_visible"] is False
        assert "Enable scrollbar" in pick_from("Custom hex code")
        start = len(term.raw)
        term.send("\x1b[B" * 3 + "\r")
        term.wait_for("Scrollbar enabled")
        wait_until(lambda: "38;2;18;52;86" in term.raw[start:], what="the restored custom thumb")
        assert session.read_settings()["scrollbar_visible"] is True
        assert "██ yellow" in pick_from("Custom hex code")
        start = len(term.raw)
        term.send("\x1b[A\r")
        wait_until(lambda: "38;2;255;196;46" in term.raw[start:], what="the yellow thumb")
        assert session.read_settings()["scrollbar_color"] == "#FFC42E"
        start = len(term.raw)
        term.send("/scrollbar default\r")
        wait_until(lambda: "38;2;34;195;243" in term.raw[start:], what="the reset cyan thumb")
        assert session.read_settings()["scrollbar_color"] == "#22C3F3"
        term.send("/quit\r")
        assert term.wait_exit() == 0
    finally:
        term.close()


@pytest.mark.parametrize("height", [None, 4])
def test_picker_swatch_keeps_its_foreground_in_regular_and_compact_layouts(height):
    rows = [("cyan", "#22C3F3"), ("violet", "#7A4DFF")]
    body = tui.picker_body("Scrollbar color", rows, [0, 1], 1, 25, height=height,
                           swatches={0: "#22C3F3", 1: "#7A4DFF"})
    expected = ["fg:#22C3F3", "fg:#7A4DFF"] if height is None else ["fg:#7A4DFF"]
    assert [ink.split()[0] for ink, text in body if text == "██"] == expected
    assert "❯ ██ violet" in "".join(text for _, text in body)


@pytest.mark.parametrize("value, expected", [(None, 100), (True, 100), (-1, 100), (101, 100), (0, 0), (45, 45)])
def test_active_opacity_validates_saved_settings(value, expected):
    assert scrollbar.active_opacity(value) == expected
