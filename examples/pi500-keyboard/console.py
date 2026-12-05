#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Tiny keyboard reference frontend: focused terminal -> local proposal."""
from __future__ import annotations

import argparse
from collections import deque
import json
import locale
import os
from pathlib import Path
import platform
import sys
import time

from keyboard_core import KeyboardController, KeyEvent
from terminal_io import (Debouncer, PasteDecoder, SemanticRecorder, cell_width,
                         clip_cells, read_replay, visible)

HELP = [
    "COMMAND: type freely; Enter prepares a local intent proposal.",
    "Tab: COMMAND / TRANSPORT. Arrows/Home/End edit; Up/Down history.",
    "TRANSPORT: J seek -5s, K/Space pause, L play (proposals only).",
    "F1 help | F2 inspect | F3 play | F4 pause | F5 stop",
    "F6 -5s | F7 +5s | F8 review | F9 cancel | F10 quit",
    "PageUp/PageDown scroll the local log and full proposal review.",
    "Ctrl-U clears text. Esc cancels proposal. Ctrl-C exits.",
    "Provider unbound: no playback, shell, network or approval is executed.",
]


def doctor() -> dict:
    try:
        model = Path("/proc/device-tree/model").read_text().rstrip("\x00\n")
    except (OSError, UnicodeError):
        model = None
    keyboards = []
    for device in sorted(Path("/sys/bus/usb/devices").glob("*")):
        try:
            vendor = (device / "idVendor").read_text().strip().lower()
            product = (device / "idProduct").read_text().strip().lower()
            if vendor == "2e8a" and product in {"0010", "0011"}:
                keyboards.append({"vendor": vendor, "product": product,
                                  "model": "Pi 500" if product == "0010" else "Pi 500+"})
        except (OSError, UnicodeError):
            continue
    try:
        import curses  # noqa: F401 -- optional CPython module
        curses_available = True
    except ImportError:
        curses_available = False
    return {
        "schema": "ae.keyboard.doctor.v1", "system": platform.system(),
        "machine": platform.machine(), "python": platform.python_version(),
        "device_tree_model": model, "matching_usb_keyboards": keyboards,
        "locale_encoding": locale.getpreferredencoding(False),
        "terminal": os.environ.get("TERM"), "stdin_is_tty": sys.stdin.isatty(),
        "curses_available": curses_available,
        "hardware_acceptance": "not_run", "provider": "unbound",
        "scope": "read-only environment observations; no firmware/input-device access",
    }


def normalize(value, curses) -> KeyEvent | None:
    if isinstance(value, KeyEvent):
        return value
    if isinstance(value, int):
        names = {curses.KEY_LEFT: "LEFT", curses.KEY_RIGHT: "RIGHT",
                 curses.KEY_UP: "UP", curses.KEY_DOWN: "DOWN",
                 curses.KEY_HOME: "HOME", curses.KEY_END: "END",
                 curses.KEY_BACKSPACE: "BACKSPACE", curses.KEY_DC: "DELETE",
                 curses.KEY_ENTER: "ENTER", curses.KEY_RESIZE: "RESIZE",
                 curses.KEY_PPAGE: "PAGE_UP", curses.KEY_NPAGE: "PAGE_DOWN"}
        names.update({curses.KEY_F0 + n: f"F{n}" for n in range(1, 11)})
        return KeyEvent(names[value]) if value in names else None
    specials = {"\r": "ENTER", "\n": "ENTER", "\t": "TAB",
                "\x7f": "BACKSPACE", "\b": "BACKSPACE", "\x03": "CTRL_C",
                "\x15": "CTRL_U", "\x1b": "ESC"}
    if value in specials:
        return KeyEvent(specials[value])
    return KeyEvent("TEXT", value) if value and value.isprintable() else None


def run_terminal(stdscr, recorder, probe: bool):
    import curses
    controller = KeyboardController()
    decoder, debounce = PasteDecoder(), Debouncer()
    messages = deque(["Ready. Local proposals only; media provider is unbound."], maxlen=80)
    stdscr.keypad(True)
    stdscr.timeout(50)
    if hasattr(curses, "set_escdelay"):
        curses.set_escdelay(30)
    cyan, dim, yellow = curses.A_BOLD, curses.A_DIM, curses.A_BOLD
    if curses.has_colors():
        try:
            curses.use_default_colors()
            curses.init_pair(1, curses.COLOR_CYAN, -1)
            curses.init_pair(2, curses.COLOR_YELLOW, -1)
            cyan, yellow = curses.color_pair(1), curses.color_pair(2)
        except curses.error:
            pass
    try:
        curses.curs_set(1)
    except curses.error:
        pass
    dirty, sequence, last_key = True, 0, "none"
    log_offset = 0
    record_error = False

    def put(y, x, text, style=0):
        h, w = stdscr.getmaxyx()
        if 0 <= y < h and 0 <= x < w - 1:
            try:
                stdscr.addstr(y, x, clip_cells(str(text), w - x - 1), style)
            except curses.error:
                pass  # terminal resized while drawing / unsupported glyph

    def draw():
        nonlocal log_offset
        h, w = stdscr.getmaxyx()
        stdscr.erase()
        if h < 10 or w < 30:
            put(0, 0, "Resize: 30 columns x 10 rows")
            put(1, 0, "Ctrl-C / F10 exits")
            stdscr.refresh()
            return
        put(0, 1, ">_ Codex | Tiny Keyboard 916 | Pi 500", cyan)
        put(1, 1, f"{controller.mode.upper()} | PROVIDER UNBOUND | LOCAL PROPOSALS", yellow)
        put(2, 1, "F1 help  Tab mode  F8 review  F9 cancel  F10 quit", dim)
        log_rows = max(1, h - 8)
        lines = []
        for message in messages:
            remaining = visible(message)
            while remaining:
                part = clip_cells(remaining, w - 2)
                lines.append(part)
                remaining = remaining[len(part):]
        log_offset = min(log_offset, max(0, len(lines) - log_rows))
        end = len(lines) - log_offset
        for row, message in enumerate(lines[max(0, end - log_rows):end], 4):
            put(row, 1, message)
        put(h - 4, 1, f"Input events {controller.event_count} | proposals {sequence} | key {last_key}", dim)
        put(h - 3, 1, ">_ ", cyan)
        available = w - 6
        start = 0
        while start < controller.cursor and cell_width(visible(controller.buffer[start:controller.cursor])) >= available:
            start += 1
        put(h - 3, 4, controller.buffer[start:])
        put(h - 2, 1, "Enter: proposal | PgUp/Dn: log | No execution", dim)
        cursor = min(w - 2, 4 + cell_width(visible(controller.buffer[start:controller.cursor])))
        try:
            stdscr.move(h - 3, cursor)
        except curses.error:
            pass
        stdscr.refresh()

    # Supported terminals wrap paste; it stays data instead of Enter/key actions.
    try:
        sys.stdout.write("\x1b[?2004h")
        sys.stdout.flush()
        while True:
            if dirty:
                draw()
                dirty = False
            try:
                raw = stdscr.get_wch()
                decoded = [raw] if raw == curses.KEY_RESIZE else decoder.feed(raw, time.monotonic())
            except curses.error:
                decoded = decoder.idle(time.monotonic())
            for value in decoded:
                event = normalize(value, curses)
                if event is None:
                    continue
                event = debounce.apply(event, controller.mode, time.monotonic())
                last_key = event.key
                dirty = True
                if event.key in {"PAGE_UP", "PAGE_DOWN"}:
                    step = max(1, stdscr.getmaxyx()[0] - 8)
                    log_offset = max(0, log_offset + (step if event.key == "PAGE_UP" else -step))
                    continue
                if probe:
                    messages.append(json.dumps({"key": event.key, "text": event.text,
                                                "repeat_hint": event.repeat}, ensure_ascii=False))
                for action in controller.feed(event):
                    if action.kind == "quit":
                        return
                    if action.kind in {"edit", "resize"}:
                        continue
                    log_offset = 0
                    if action.kind == "help":
                        messages.extend(HELP)
                    elif action.kind == "proposal":
                        sequence += 1
                        messages.append(f"P{sequence:04d} PROPOSED " + json.dumps(action.payload, ensure_ascii=False))
                    elif action.kind == "preview":
                        messages.append("REVIEW / NOT AUTHORIZED " + json.dumps(action.payload, ensure_ascii=False))
                    else:
                        messages.append(action.kind.upper() + " " + json.dumps(action.payload, ensure_ascii=False))
                    if recorder and not record_error:
                        try:
                            recorder.write(action, controller.mode)
                        except (OSError, ValueError) as error:
                            record_error = True
                            messages.append("RECORDING STOPPED: " + str(error))
    finally:
        sys.stdout.write("\x1b[?2004l")
        sys.stdout.flush()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--doctor", action="store_true", help="print environment observations; no hardware mutation")
    mode.add_argument("--replay", type=Path, help="replay normalized JSONL events without a terminal")
    mode.add_argument("--probe", action="store_true", help="show decoded keys inside this focused terminal only")
    parser.add_argument("--record", type=Path, help="create a private semantic JSONL file; never overwrite")
    args = parser.parse_args(argv)
    if args.record and (args.doctor or args.replay):
        parser.error("--record is only for an interactive session")
    try:
        locale.setlocale(locale.LC_ALL, "")
    except locale.Error:
        pass
    if args.doctor:
        print(json.dumps(doctor(), ensure_ascii=False, indent=2))
        return 0
    if args.replay:
        try:
            controller = KeyboardController()
            for event in read_replay(args.replay):
                actions = controller.feed(event)
                print(json.dumps({"event": event.key, "actions": [
                    {"kind": a.kind, "payload": a.payload} for a in actions]}, ensure_ascii=False))
                if any(a.kind == "quit" for a in actions):
                    break
            print(json.dumps({"snapshot": controller.snapshot(), "execution": "not_started"}, ensure_ascii=False))
            return 0
        except (OSError, ValueError, TypeError) as error:
            print(f"Replay error: {error}", file=sys.stderr)
            return 2
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        parser.error("interactive mode requires a terminal; use --doctor or --replay")
    recorder = None
    try:
        import curses
        if args.record:
            recorder = SemanticRecorder(args.record)
        curses.wrapper(run_terminal, recorder, args.probe)
        return 0
    except KeyboardInterrupt:
        return 0
    except (ImportError, OSError, ValueError) as error:
        print(f"Keyboard console: {error}", file=sys.stderr)
        return 2
    except curses.error as error:
        print(f"Terminal error: {error}", file=sys.stderr)
        return 2
    finally:
        if recorder:
            recorder.close()


if __name__ == "__main__":
    raise SystemExit(main())
