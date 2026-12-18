"""The shell script and terminal command share one validated appearance preference."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from freehand import scrollbar, session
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
    bad = run("#123")
    assert bad.returncode == 2 and "six-digit hex color" in bad.stderr
    assert session.read_settings()["scrollbar_color"] == "#12ABCD"


@pytest.mark.parametrize("name, color", [
    ("default", "#AF87FF"), ("teal", "#00AFFF"), ("skyblue", "#5F87FF"), ("blue", "#5F5FFF"), ("lightblue", "#87AFFF"),
])
def test_scrollbar_presets_save_hex_codes(name, color):
    assert scrollbar.set_color(name) == color
    assert session.read_settings()["scrollbar_color"] == color


def test_scrollbar_color_script_offers_teal_when_enter_is_pressed(monkeypatch, capsys):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: "")
    assert scrollbar.main([]) == 0
    assert "#00AFFF" in capsys.readouterr().out
    assert session.read_settings()["scrollbar_color"] == "#00AFFF"


def test_scrollbar_picker_applies_a_preset_and_custom_color_and_can_cancel(tmp_path, isolated_home):
    session.set_trust(tmp_path, True)
    session.save_setting("auth", "none")
    session.save_setting("api_base", "http://127.0.0.1:1")
    session.save_setting("theme", "dark")
    scrollbar.set_color("lightblue")
    env = environment(tmp_path, isolated_home, PROMPT_TOOLKIT_COLOR_DEPTH="DEPTH_24_BIT")
    term = Pty([], tmp_path, env, cols=80, rows=20)
    try:
        term.wait_for("Ask anything")
        term.send("/help\r")
        term.wait_for("ctrl+o")
        wait_until(lambda: "38;2;94;122;178" in term.raw, what="the saved lightblue thumb at 70% opacity")

        def pick_from(current):
            before = len(term.text)
            term.send("/scrollbar-color\r")
            wait_until(lambda: f"❯ {current}" in term.text[before:], timeout=5,
                       what=f"{current} highlighted in the picker")

        pick_from("lightblue")
        start = len(term.raw)
        term.send("\x1b[A\x1b[A\r")
        wait_until(lambda: "38;2;66;94;178" in term.raw[start:], what="the live skyblue thumb")
        assert session.read_settings()["scrollbar_color"] == "#5F87FF"
        pick_from("skyblue")
        term.send("\x1b[B" * 3 + "\r")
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
        start = len(term.raw)
        term.send("/scrollbar-color default\r")
        wait_until(lambda: "38;2;122;94;178" in term.raw[start:], what="the original purple thumb")
        assert session.read_settings()["scrollbar_color"] == "#AF87FF"
        term.send("/quit\r")
        assert term.wait_exit() == 0
    finally:
        term.close()
