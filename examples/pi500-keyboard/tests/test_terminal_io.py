# SPDX-License-Identifier: Apache-2.0
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from keyboard_core import Action, KeyEvent, KeyboardController
from terminal_io import (Debouncer, PasteDecoder, SemanticRecorder, cell_width,
                         clip_cells, read_replay, visible)
from console import doctor, normalize


class TerminalIOTests(unittest.TestCase):
    def decode(self, text):
        decoder, events = PasteDecoder(), []
        for c in text:
            events.extend(decoder.feed(c, 1.0))
        return decoder, events

    def test_multiline_bracketed_paste_is_one_data_event(self):
        _, events = self.decode("\x1b[200~q\nJ; $(echo x)\x1b[201~")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].key, "PASTE")
        core = KeyboardController()
        core.feed(KeyEvent("TAB"))
        actions = core.feed(events[0])
        self.assertEqual(core.mode, "command")
        self.assertEqual(core.buffer, "q J; $(echo x)")
        self.assertFalse(any(a.kind == "proposal" for a in actions))

    def test_oversized_and_late_paste_discard_until_end(self):
        _, events = self.decode("\x1b[200~" + "a" * 9000 + "\x1b[201~")
        self.assertEqual(events, [])
        decoder, _ = self.decode("\x1b[200~abc")
        self.assertEqual(decoder.idle(12.0), [])
        result = []
        for c in "\nJ\x1b[201~":
            result.extend(decoder.feed(c, 12.1))
        self.assertEqual(result, [])
        self.assertFalse(decoder.pasting)

    def test_escape_and_unknown_sequence(self):
        decoder, events = self.decode("\x1b")
        self.assertEqual(events, [])
        self.assertEqual(decoder.idle(1.2), [KeyEvent("ESC")])
        _, events = self.decode("\x1b[99;2~q")
        self.assertEqual(events, ["q"])

    def test_unsupported_escape_families_never_leak_tails(self):
        for sequence in ("\x1bO1;2P", "\x1b[" + "1;" * 100 + "~",
                         "\x1b]0;not a keyboard command\x07", "\x1bPdata\x1b\\"):
            _, events = self.decode(sequence + "q")
            self.assertEqual(events, ["q"])

    def test_known_keys_and_unicode_normalize(self):
        import curses
        self.assertEqual(normalize("æ", curses), KeyEvent("TEXT", "æ"))
        self.assertEqual(normalize("q", curses), KeyEvent("TEXT", "q"))
        for value in ("\r", "\n", curses.KEY_ENTER):
            self.assertEqual(normalize(value, curses).key, "ENTER")
        for value in ("\b", "\x7f", curses.KEY_BACKSPACE):
            self.assertEqual(normalize(value, curses).key, "BACKSPACE")
        self.assertEqual(normalize(curses.KEY_F0 + 10, curses).key, "F10")
        self.assertIsNone(normalize("\x00", curses))

    def test_controls_and_cell_width(self):
        self.assertNotIn("\x1b", visible("a\x1b[31m"))
        self.assertNotIn("\n", visible("a\nb"))
        self.assertEqual(cell_width("界a"), 3)
        self.assertEqual(clip_cells("界a", 2), "界")
        self.assertEqual(clip_cells("e\u0301x", 1), "e\u0301")

    def test_debounce_edits_unaffected_actions_bounded(self):
        d = Debouncer()
        self.assertFalse(d.apply(KeyEvent("F3"), "command", 1).repeat)
        self.assertTrue(d.apply(KeyEvent("F3"), "command", 1.05).repeat)
        self.assertFalse(d.apply(KeyEvent("TEXT", "q"), "command", 1.06).repeat)
        self.assertFalse(d.apply(KeyEvent("TEXT", "q"), "command", 1.07).repeat)

    def test_tab_burst_does_not_toggle_back_after_mode_change(self):
        d, core = Debouncer(), KeyboardController()
        core.feed(d.apply(KeyEvent("TAB"), core.mode, 1.0))
        core.feed(d.apply(KeyEvent("TAB"), core.mode, 1.05))
        self.assertEqual(core.mode, "transport")

    def test_record_is_semantic_private_and_non_overwriting(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "events.jsonl"
            writer = SemanticRecorder(path, max_records=1)
            try:
                self.assertIsNone(writer.write(Action("edit", {"buffer": "private draft"}), "command"))
                writer.write(Action("proposal", {"kind": "intent", "text": "æ"}), "command")
                with self.assertRaises(ValueError):
                    writer.write(Action("preview"), "command")
            finally:
                writer.close()
            data = json.loads(path.read_text())
            self.assertEqual(data["provider"], "unbound")
            self.assertEqual(data["execution"], "not_started")
            self.assertNotIn("private draft", path.read_text())
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                SemanticRecorder(path)

    def test_replay_rejects_bad_shapes_and_limits(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "events.jsonl"
            for content in ('[]\n', '{"key":"TEXT","repeat":1}\n', '{"key":"TEXT","extra":0}\n',
                            'x' * 17000 + '\n', '{"key":"TEXT","text":2}\n'):
                path.write_text(content)
                with self.assertRaises(ValueError):
                    list(read_replay(path))
            path.write_text('{"key":"TEXT","text":"æ"}\n{"key":"ENTER"}\n')
            self.assertEqual(list(read_replay(path))[0], KeyEvent("TEXT", "æ"))

    def test_doctor_does_not_claim_hardware_acceptance(self):
        result = doctor()
        self.assertEqual(result["hardware_acceptance"], "not_run")
        self.assertEqual(result["provider"], "unbound")


if __name__ == "__main__":
    unittest.main()
