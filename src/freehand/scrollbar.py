"""The terminal scrollbar's thumb color, shared by the slash command and shell script."""
from __future__ import annotations

import argparse
import re
import sys

SETTING = "scrollbar_color"
DEFAULT_COLOR = "#AF87FF"
BLUE = "#87AFFF"


class InvalidColor(ValueError):
    pass


def parse_color(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    if value.lower() == "default":
        return DEFAULT_COLOR
    if value.lower() == "blue":
        return BLUE
    if re.fullmatch(r"#?[0-9a-fA-F]{6}", value):
        return "#" + value.lstrip("#").upper()
    return None


def set_color(value: str) -> str:
    """Validate and save a thumb color to the user's settings, returning the RGB code."""
    from freehand import session

    color = parse_color(value)
    if color is None:
        raise InvalidColor("Enter a six-digit hex color (e.g. #87AFFF), blue, or default.")
    session.save_setting(SETTING, color)
    return color


def main(argv: list[str] | None = None) -> int:
    from freehand import session

    parser = argparse.ArgumentParser(prog="freehand-scrollbar-color", description="Set the FreeHand scrollbar color.")
    parser.add_argument("color", nargs="?", help="a hex RGB code, blue (#87AFFF), or default (#AF87FF)")
    value = parser.parse_args(argv).color
    if value is None:
        if not sys.stdin.isatty():
            parser.error("provide a color argument when not running in a terminal")
        try:
            value = input(f"Scrollbar color [{BLUE}] (hex code, blue, or default): ").strip() or BLUE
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
