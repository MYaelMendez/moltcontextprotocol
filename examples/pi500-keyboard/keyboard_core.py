# SPDX-License-Identifier: Apache-2.0
"""Deterministic, stdlib-only keyboard reducer. No providers or command execution.

All media controls create local proposals. F8 previews; neither Enter nor F8
authorizes or executes anything. Editing indexes Unicode code points rather
than grapheme clusters. The terminal adapter is responsible for key decoding
and focus/paste handling; it must not claim to detect repeats it cannot observe.
"""
from copy import deepcopy
from dataclasses import dataclass, field


@dataclass(frozen=True)
class KeyEvent:
    key: str
    text: str = ""
    repeat: bool = False


@dataclass(frozen=True)
class Action:
    kind: str
    payload: dict = field(default_factory=dict)


class KeyboardController:
    MAX_CHARS = 2048
    MAX_HISTORY = 50
    MEDIA_KEYS = {
        "F2": ("media.inspect", {}),
        "F3": ("media.play", {}),
        "F4": ("media.pause", {}),
        "F5": ("media.stop", {}),
        "F6": ("media.seek_relative", {"offsetUs": -5_000_000}),
        "F7": ("media.seek_relative", {"offsetUs": 5_000_000}),
    }

    def __init__(self):
        self.buffer = ""
        self.cursor = 0
        self.mode = "command"
        self.history = []
        self.pending = None
        self.event_count = 0
        self._history_index = None
        self._draft = ("", 0)

    def snapshot(self):
        """Serializable defensive snapshot; it is neither authority nor evidence."""
        return deepcopy({"buffer": self.buffer, "cursor": self.cursor,
            "mode": self.mode, "history": self.history, "pending": self.pending,
            "event_count": self.event_count, "history_index": self._history_index,
            "history_draft": {"buffer": self._draft[0], "cursor": self._draft[1]}})

    @staticmethod
    def _text(text):
        # A pasted newline/control character never turns into a key command.
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        text = text.replace("\n", " ").replace("\t", " ")
        return "".join(c for c in text if ord(c) >= 32 and not 127 <= ord(c) < 160)

    def _edit_action(self):
        return Action("edit", {"buffer": self.buffer, "cursor": self.cursor})

    def _detach_history(self):
        self._history_index = None
        self._draft = ("", 0)

    def _insert(self, text):
        text = self._text(text)
        accepted = text[:self.MAX_CHARS - len(self.buffer)]
        actions = []
        if accepted:
            self._detach_history()
            self.buffer = self.buffer[:self.cursor] + accepted + self.buffer[self.cursor:]
            self.cursor += len(accepted)
            actions.append(self._edit_action())
        if len(accepted) < len(text):
            actions.append(Action("limit", {"max_chars": self.MAX_CHARS,
                "discarded": len(text) - len(accepted)}))
        return actions

    def _propose(self, capability, arguments):
        proposal = {"kind": "capability", "capability": capability,
                    "arguments": deepcopy(arguments)}
        if proposal == self.pending:
            return []
        self.pending = proposal
        return [Action("proposal", deepcopy(self.pending))]

    def _cancel(self):
        had_pending = self.pending is not None
        self.pending = None
        return [Action("cancel", {"had_pending": had_pending})]

    def _history(self, direction):
        if not self.history:
            return []
        if self._history_index is None:
            if direction > 0:
                return []
            self._draft = (self.buffer, self.cursor)
            self._history_index = len(self.history) - 1
        else:
            self._history_index = max(0, self._history_index + direction)
        if self._history_index >= len(self.history):
            self.buffer, self.cursor = self._draft
            self._detach_history()
        else:
            self.buffer = self.history[self._history_index]
            self.cursor = len(self.buffer)
        return [self._edit_action()]

    def feed(self, event):
        """Reduce one normalized event into local-state actions/proposals only."""
        if not isinstance(event, KeyEvent) or not isinstance(event.key, str) or not isinstance(event.text, str) or not isinstance(event.repeat, bool):
            raise TypeError("Expected KeyEvent(str, str, bool)")
        self.event_count += 1
        key = event.key
        if key == "RESIZE":
            return [Action("resize")]
        if event.repeat and (key in self.MEDIA_KEYS or key in {
                "ENTER", "TAB", "ESC", "F1", "F8", "F9", "F10", "CTRL_C"}
                or (self.mode == "transport" and key in {"TEXT", "SPACE", "PASTE"})):
            return []
        if key in {"F10", "CTRL_C"}:
            return [Action("quit")]
        if key == "F1":
            return [Action("help")]
        if key in self.MEDIA_KEYS:
            return self._propose(*self.MEDIA_KEYS[key])
        if key == "F8":
            return [Action("preview", {"pending": deepcopy(self.pending)})]
        if key == "F9":
            return self._cancel()
        if key == "ESC":
            actions = self._cancel()
            if self.mode != "command":
                self.mode = "command"
                actions.append(Action("mode", {"mode": self.mode}))
            return actions
        if key == "TAB":
            self.mode = "transport" if self.mode == "command" else "command"
            return [Action("mode", {"mode": self.mode})]
        if key == "PASTE":
            actions = []
            if self.mode != "command":
                self.mode = "command"
                actions.append(Action("mode", {"mode": self.mode}))
            return actions + self._insert(event.text)
        if self.mode == "transport":
            text = " " if key == "SPACE" else event.text if key == "TEXT" else ""
            if text not in {"j", "J", "k", "K", "l", "L", " "}:
                return []
            shortcut = {"j": ("media.seek_relative", {"offsetUs": -5_000_000}),
                        "k": ("media.pause", {}), "l": ("media.play", {}),
                        " ": ("media.pause", {})}.get(text.lower())
            return self._propose(*shortcut) if shortcut else []
        if key in {"TEXT", "SPACE"}:
            return self._insert(" " if key == "SPACE" else event.text)
        if key == "ENTER":
            if not self.buffer.strip():
                return []
            self.pending = {"kind": "intent", "text": self.buffer}
            self.history.append(self.buffer)
            self.history = self.history[-self.MAX_HISTORY:]
            self.buffer, self.cursor = "", 0
            self._detach_history()
            return [Action("proposal", deepcopy(self.pending)), self._edit_action()]
        if key in {"UP", "DOWN"}:
            return self._history(-1 if key == "UP" else 1)
        before = (self.buffer, self.cursor)
        if key == "LEFT":
            self.cursor = max(0, self.cursor - 1)
        elif key == "RIGHT":
            self.cursor = min(len(self.buffer), self.cursor + 1)
        elif key == "HOME":
            self.cursor = 0
        elif key == "END":
            self.cursor = len(self.buffer)
        elif key == "BACKSPACE" and self.cursor:
            self._detach_history()
            self.buffer = self.buffer[:self.cursor - 1] + self.buffer[self.cursor:]
            self.cursor -= 1
        elif key == "DELETE" and self.cursor < len(self.buffer):
            self._detach_history()
            self.buffer = self.buffer[:self.cursor] + self.buffer[self.cursor + 1:]
        elif key == "CTRL_U":
            self._detach_history()
            self.buffer, self.cursor = "", 0
        return [self._edit_action()] if before != (self.buffer, self.cursor) else []
