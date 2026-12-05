"""Headless contract tests; no hardware, providers or physical effects."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from keyboard_core import KeyboardController, KeyEvent


class KeyboardCoreTests(unittest.TestCase):
    def setUp(self):
        self.c = KeyboardController()

    def key(self, key, text="", repeat=False):
        return self.c.feed(KeyEvent(key, text, repeat))

    def submit(self, text):
        self.key("TEXT", text)
        return self.key("ENTER")

    def test_unicode_case_spaces_q_and_no_colon_parser(self):
        text = " q Æ Café 🤳  :run $(anything) "
        actions = self.submit(text)
        self.assertEqual(self.c.pending, {"kind":"intent", "text":text})
        self.assertEqual(actions[0].kind, "proposal")
        self.assertFalse(any(a.kind == "quit" for a in actions))

    def test_cursor_insert_backspace_delete_and_bounds(self):
        self.key("TEXT", "Aæ🤳Z")
        self.key("LEFT"); self.key("BACKSPACE")
        self.assertEqual((self.c.buffer, self.c.cursor), ("AæZ", 2))
        self.key("TEXT", "é"); self.key("DELETE")
        self.assertEqual(self.c.buffer, "Aæé")
        self.key("HOME"); self.key("LEFT"); self.key("BACKSPACE")
        self.assertEqual(self.c.cursor, 0)
        self.key("END"); self.key("RIGHT"); self.key("DELETE")
        self.assertEqual((self.c.buffer, self.c.cursor), ("Aæé", 3))

    def test_history_restores_draft_and_cursor(self):
        self.submit("First"); self.submit("Second")
        self.key("TEXT", "my draft"); self.key("LEFT")
        self.key("UP"); self.assertEqual(self.c.buffer, "Second")
        self.key("UP"); self.key("UP"); self.assertEqual(self.c.buffer, "First")
        self.key("DOWN"); self.key("DOWN")
        self.assertEqual((self.c.buffer, self.c.cursor), ("my draft", 7))

    def test_editing_history_detaches_without_changing_history(self):
        self.submit("old"); self.key("UP"); self.key("TEXT", "!")
        self.key("DOWN"); self.assertEqual(self.c.buffer, "old!")
        self.assertEqual(self.c.history, ["old"])
        self.key("UP"); self.key("DOWN")
        self.assertEqual(self.c.buffer, "old!")

    def test_history_is_bounded(self):
        for i in range(55): self.submit(str(i))
        self.assertEqual(len(self.c.history), 50)
        self.assertEqual((self.c.history[0], self.c.history[-1]), ("5", "54"))

    def test_buffer_bound_preserves_suffix(self):
        self.key("TEXT", "a" * 2047); self.key("HOME")
        actions = self.key("PASTE", "XY")
        self.assertEqual(self.c.buffer, "X" + "a" * 2047)
        self.assertEqual(self.c.cursor, 1)
        self.assertEqual(actions[-1].payload["discarded"], 1)

    def test_whitespace_enter_and_q_are_not_commands(self):
        self.key("TEXT", " ")
        self.assertEqual(self.key("ENTER"), [])
        self.key("TEXT", "q")
        self.assertIsNone(self.c.pending)
        self.assertEqual(self.c.buffer, " q")

    def test_repeat_guard_and_editing_repeats(self):
        self.key("TEXT", "abc", repeat=True)
        self.key("LEFT", repeat=True); self.key("BACKSPACE", repeat=True)
        self.assertEqual(self.c.buffer, "ac")
        for key in ("ENTER", "TAB", "F2", "F3", "F4", "F5", "F6", "F7", "F10", "CTRL_C"):
            self.assertEqual(self.key(key, repeat=True), [])
        self.assertEqual(self.c.mode, "command")
        self.assertIsNone(self.c.pending)

    def test_command_and_transport_are_isolated(self):
        self.key("TEXT", "jkl ")
        self.assertIsNone(self.c.pending)
        self.key("TAB")
        self.assertEqual(self.key("ENTER"), [])
        self.key("BACKSPACE"); self.key("CTRL_U")
        self.key("TEXT", "J")
        self.assertEqual(self.c.pending["arguments"], {"offsetUs":-5_000_000})
        self.key("TEXT", "K"); self.assertEqual(self.c.pending["capability"], "media.pause")
        self.key("TEXT", "L"); self.assertEqual(self.c.pending["capability"], "media.play")
        self.key("SPACE"); self.assertEqual(self.c.pending["capability"], "media.pause")
        self.assertEqual(self.c.buffer, "jkl ")
        self.assertEqual(self.key("TEXT", "j", repeat=True), [])
        self.assertEqual(self.key("PASTE", "q", repeat=True), [])
        self.assertEqual(self.c.mode, "transport")

    def test_atomic_paste_never_submits_or_becomes_shortcut(self):
        self.key("TAB")
        actions = self.key("PASTE", "j\r\nq\t\x03\x1b\x7fÆ")
        self.assertEqual(self.c.buffer, "j q Æ")
        self.assertEqual(self.c.mode, "command")
        self.assertIsNone(self.c.pending)
        self.assertEqual([a.kind for a in actions], ["mode", "edit"])

    def test_text_chunk_stays_data(self):
        self.key("TEXT", "q\nF10\t:publish")
        self.assertEqual(self.c.buffer, "q F10 :publish")
        self.assertIsNone(self.c.pending)
        self.key("TAB")
        self.assertEqual(self.key("TEXT", "jkl"), [])

    def test_media_function_keys_only_propose(self):
        for key, expected in KeyboardController.MEDIA_KEYS.items():
            actions = self.key(key)
            self.assertEqual([a.kind for a in actions], ["proposal"])
            self.assertEqual(self.c.pending["capability"], expected[0])
            self.assertEqual(self.c.pending["arguments"], expected[1])

    def test_identical_capability_proposals_coalesce(self):
        self.assertEqual(self.key("F3")[0].kind, "proposal")
        self.assertEqual(self.key("F3"), [])
        self.key("TAB")
        self.assertEqual(self.key("TEXT", "l"), [])
        self.assertEqual(self.key("TEXT", " ")[0].payload["capability"], "media.pause")
        self.assertEqual(self.key("TEXT", " "), [])
        self.assertEqual(self.key("TEXT", "K"), [])
        self.key("F9")
        self.assertEqual(self.key("F4")[0].kind, "proposal")

    def test_preview_cancel_escape_and_quit(self):
        self.assertEqual(self.key("F1")[0].kind, "help")
        self.assertIsNone(self.key("F8")[0].payload["pending"])
        self.key("F3"); self.key("TAB")
        self.assertEqual(self.key("F8")[0].payload["pending"], self.c.pending)
        self.assertEqual([a.kind for a in self.key("ESC")], ["cancel", "mode"])
        self.assertIsNone(self.c.pending); self.assertEqual(self.c.mode, "command")
        self.submit("draft"); self.key("F9"); self.assertIsNone(self.c.pending)
        for key in ("F10", "CTRL_C"): self.assertEqual(self.key(key)[0].kind, "quit")

    def test_snapshots_actions_and_replay_are_independent(self):
        events = [KeyEvent("TEXT", "Æ draft"), KeyEvent("ENTER"), KeyEvent("F6"), KeyEvent("RESIZE")]
        other = KeyboardController()
        for event in events: self.assertEqual(self.c.feed(event), other.feed(event))
        snapshot = self.c.snapshot()
        self.assertEqual(json.loads(json.dumps(snapshot)), other.snapshot())
        self.assertEqual(snapshot["event_count"], 4)
        snapshot["pending"]["arguments"]["offsetUs"] = 999
        self.assertEqual(self.c.pending["arguments"]["offsetUs"], -5_000_000)
        action = self.key("F3")[0]; action.payload["capability"] = "changed"
        self.assertEqual(self.c.pending["capability"], "media.play")

    def test_combining_marks_preserved_with_code_point_editing(self):
        text = "e\u0301👩\u200d💻"
        self.key("PASTE", text)
        self.assertEqual(self.c.buffer, text)
        self.assertEqual(self.c.cursor, len(text))
        self.key("BACKSPACE")
        self.assertEqual(self.c.buffer, text[:-1])


if __name__ == "__main__":
    unittest.main()
