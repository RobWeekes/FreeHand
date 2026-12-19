"""The terminal scrollbar's thumb color, shared by the slash command and shell script."""
from __future__ import annotations

import argparse
import re
import sys

SETTING = "scrollbar_color"
VISIBLE_SETTING = "scrollbar_visible"
OPACITY_SETTING = "scrollbar_idle_opacity"
ACTIVE_OPACITY_SETTING = "scrollbar_active_opacity"
DEFAULT_OPACITY = 70
DEFAULT_ACTIVE_OPACITY = 100
DEFAULT_COLOR = "#22C3F3"
PRESETS = {
    "cyan": DEFAULT_COLOR,
    "lightblue": "#87AFFF",
    "skyblue": "#5F87FF",
    "royalblue": "#3A78FF",
    "blue": "#5F5FFF",
    "violet": "#7A4DFF",
    "purple": "#AF87FF",
    "magenta": "#D43DD0",
    "pink": "#FF4D8D",
    "red": "#FF4A4A",
    "orange": "#FF8A2A",
    "yellow": "#FFC42E",
}


def idle_opacity(value: object) -> int:
    return value if type(value) is int and 0 <= value <= 100 else DEFAULT_OPACITY


def active_opacity(value: object) -> int:
    return value if type(value) is int and 0 <= value <= 100 else DEFAULT_ACTIVE_OPACITY


class InvalidColor(ValueError):
    pass


def parse_color(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    name = value.lower()
    if name == "default":
        return DEFAULT_COLOR
    if name in PRESETS:
        return PRESETS[name]
    if re.fullmatch(r"#?[0-9a-fA-F]{6}", value):
        return "#" + value.lstrip("#").upper()
    return None


def set_color(value: str) -> str:
    """Validate and save a thumb color to the user's settings, returning the RGB code."""
    from freehand import session

    color = parse_color(value)
    if color is None:
        raise InvalidColor(f"Enter a six-digit hex color (e.g. #3A78FF) or one of: default, {', '.join(PRESETS)}.")
    session.save_setting(SETTING, color)
    return color


def main(argv: list[str] | None = None) -> int:
    from freehand import session

    parser = argparse.ArgumentParser(prog="freehand-scrollbar-color", description="Set the FreeHand scrollbar color.")
    parser.add_argument("color", nargs="?", help=f"a hex RGB code or one of: default, {', '.join(PRESETS)}")
    value = parser.parse_args(argv).color
    if value is None:
        if not sys.stdin.isatty():
            parser.error("provide a color argument when not running in a terminal")
        try:
            value = input(f"Scrollbar color [cyan {PRESETS['cyan']}] (hex code or preset): ").strip() or "cyan"
        except (EOFError, KeyboardInterrupt):
            return 1
    try:
        color = set_color(value)
    except InvalidColor as exc:
        parser.error(str(exc))
    except (OSError, session.SettingsError) as exc:
        print(f"Could not save scrollbar color: {exc}", file=sys.stderr)
        return 2
    print(f"Scrollbar color: {color} (used when FreeHand next starts)")
    return 0
