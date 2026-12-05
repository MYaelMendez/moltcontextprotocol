# SPDX-License-Identifier: Apache-2.0
"""Bounded terminal input/record helpers. No media, MCP or shell execution."""
from __future__ import annotations

import json
import os
import unicodedata
from pathlib import Path

from keyboard_core import KeyEvent

MAX_TEXT = 2048
MAX_LINE_BYTES = 16384
MAX_REPLAY_EVENTS = 4096


def visible(text: str) -> str:
    """Keep untrusted input from introducing terminal control sequences."""
    return "".join(c if unicodedata.category(c)[0] != "C" else "?" for c in text)


def cell_width(text: str) -> int:
    return sum(0 if unicodedata.combining(c) else
               2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def clip_cells(text: str, width: int) -> str:
    result, used = [], 0
    for c in visible(text):
        size = cell_width(c)
        if used + size > max(0, width):
            break
        result.append(c)
        used += size
    return "".join(result)


class PasteDecoder:
    """Decode bracketed paste as one data event, across terminal read timeouts.

    Incomplete/oversized paste is discarded, never converted into commands.
    Curses handles normal function-key sequences before this decoder.
    """
    START, END = "\x1b[200~", "\x1b[201~"

    def __init__(self):
        self.prefix = ""
        self.family = ""
        self.string_escape = False
        self.pasting = False
        self.body = ""
        self.tail = ""
        self.overflow = False
        self.started = 0.0

    def feed(self, value: str | int, now: float) -> list[str | int | KeyEvent]:
        if self.pasting:
            if now - self.started > 10:
                self.overflow = True
                self.body = ""
            if not isinstance(value, str):
                return []
            self.tail += value
            if self.tail.endswith(self.END):
                self.body += self.tail[:-len(self.END)]
                text = self.body
                overflow = self.overflow or len(text) > MAX_TEXT
                self.__init__()
                return [KeyEvent("PASTE", text=text)] if not overflow else []
            if len(self.tail) > len(self.END):
                self.body += self.tail[:-len(self.END)]
                self.tail = self.tail[-len(self.END):]
                if len(self.body) > MAX_TEXT:
                    self.overflow = True
                    self.body = ""
            return []
        if self.family:
            if not isinstance(value, str):
                self.family, self.prefix = "", ""
                return [value]
            if self.family == "ESC":
                if value in "[O":
                    self.family = "CSI" if value == "[" else "SS3"
                    self.prefix += value
                elif value in "]P^_":
                    self.family, self.prefix = "STRING", ""
                else:
                    self.family, self.prefix = "", ""  # unknown Alt chord
                return []
            if self.family == "STRING":
                if value == "\x07" or (self.string_escape and value == "\\"):
                    self.family, self.string_escape = "", False
                else:
                    self.string_escape = value == "\x1b"
                return []
            candidate = self.prefix + value
            self.prefix = candidate if self.START.startswith(candidate) else ""
            if candidate == self.START and self.family == "CSI":
                self.prefix, self.family = "", ""
                self.pasting, self.started = True, now
            elif "@" <= value <= "~":
                self.prefix, self.family = "", ""  # final byte; no tail leaks
            return []
        if value == "\x1b":
            self.prefix, self.family = value, "ESC"
            self.started = now
            return []
        return [value]

    def idle(self, now: float) -> list[KeyEvent]:
        if self.family == "ESC" and now - self.started >= 0.12:
            self.prefix, self.family = "", ""
            return [KeyEvent("ESC")]
        if self.pasting and now - self.started > 10:
            # Keep discarding until the closing marker; late paste must not
            # become commands. Ctrl-C still interrupts the terminal session.
            self.overflow = True
            self.body = ""
        return []


class Debouncer:
    """Suppress short duplicate action bursts; this is not key-up detection."""
    def __init__(self):
        self.previous = None
        self.at = -1.0

    def apply(self, event: KeyEvent, mode: str, now: float) -> KeyEvent:
        signature = (event.key, event.text, mode if event.key in {"TEXT", "SPACE"} else "")
        action = event.key in {"ENTER", "TAB", "ESC", "F1", "F2", "F3",
                              "F4", "F5", "F6", "F7", "F8", "F9", "F10"}
        action |= mode == "transport" and event.key in {"TEXT", "SPACE"}
        repeated = action and signature == self.previous and now - self.at < 0.18
        self.previous, self.at = signature, now
        return KeyEvent(event.key, event.text, event.repeat or repeated)


def read_replay(path: Path):
    """Read a bounded normalized-event fixture, never a command script."""
    with path.open("rb") as source:
        for index in range(MAX_REPLAY_EVENTS + 1):
            line = source.readline(MAX_LINE_BYTES + 1)
            if not line:
                return
            if index == MAX_REPLAY_EVENTS or len(line) > MAX_LINE_BYTES:
                raise ValueError("Replay exceeds the event or line-size limit")
            try:
                data = json.loads(line)
            except (ValueError, UnicodeError) as error:
                raise ValueError(f"Invalid JSON at event {index + 1}") from error
            if not isinstance(data, dict) or set(data) - {"key", "text", "repeat"}:
                raise ValueError(f"Invalid event fields at event {index + 1}")
            if not isinstance(data.get("key"), str):
                raise ValueError("Event key must be a string")
            if not isinstance(data.get("text", ""), str) or len(data.get("text", "")) > MAX_TEXT:
                raise ValueError("Event text must be a bounded string")
            if not isinstance(data.get("repeat", False), bool):
                raise ValueError("Event repeat must be boolean")
            yield KeyEvent(**data)


class SemanticRecorder:
    """Opt-in, private, exclusive-create JSONL. No raw keystroke recording."""
    def __init__(self, path: Path, max_records: int = 512, max_bytes: int = 1048576):
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(path, flags, 0o600)
        self.file = os.fdopen(descriptor, "w", encoding="utf-8")
        self.max_records, self.max_bytes = max_records, max_bytes
        self.count, self.size = 0, 0

    def write(self, action, mode: str) -> dict | None:
        if action.kind not in {"proposal", "cancel", "preview"}:
            return None
        record = {
            "schema": "ae.keyboard.event.v1", "sequence": self.count + 1,
            "kind": action.kind, "payload": action.payload, "mode": mode,
            "provider": "unbound", "execution": "not_started",
        }
        encoded = json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"
        size = len(encoded.encode("utf-8"))
        if self.count >= self.max_records or self.size + size > self.max_bytes:
            raise ValueError("Recording limit reached; keyboard remains usable")
        self.file.write(encoded)
        self.file.flush()
        self.count += 1
        self.size += size
        return record

    def close(self):
        self.file.close()
