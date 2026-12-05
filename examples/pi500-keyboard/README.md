# Codex 🚧⌨️ · Pi 500 keyboard foundation

**Working reference frontend: focused Linux terminal → normalized input → local typed proposal.**

Part of æ Studio · Agentic Environments / Tiny916. This example runs independently of the Rust mcpfs workspace. It uses Python 3.10+ and the standard-library curses module; no pip packages, network connection, FUSE mount, root access or keyboard-firmware change is needed for the keyboard console.

The input core and pseudo-terminal behavior have been tested on Linux x86_64. Physical Raspberry Pi 500 acceptance remains pending. Media providers are deliberately unbound: the example prepares and reviews proposals, not playback or execution receipts.

## Run

From the repository root in a UTF-8 Linux terminal:

```sh
python3 examples/pi500-keyboard/console.py --doctor
python3 examples/pi500-keyboard/console.py
```

Use `--probe` to see logical keys and text decoded inside the focused console. It does not read other applications, `/dev/input`, raw USB reports or keyboard firmware.

```sh
python3 examples/pi500-keyboard/console.py --probe
```

If Python lacks curses, install the distributor's Python/curses support. `--doctor` reports module availability. It reads only system/USB identity metadata; its output is not a passed hardware test. A supported Unicode font affects glyph display, not the stored text.

## Controls

| Input | Local effect |
| --- | --- |
| Text, including `q`, `æ`, accents and spaces | Edit the command buffer |
| Enter | Prepare a freeform intent proposal; empty input does nothing |
| Left/Right, Home/End, Backspace/Delete | Edit by Unicode code point |
| Up/Down | Browse history and restore the unfinished draft |
| Ctrl-U in command mode | Clear the input buffer |
| Tab | Switch command / transport mode |
| J / K or Space / L in transport mode | Propose seek −5 s / pause / play |
| F1 | Help |
| F2 / F3 / F4 / F5 | Propose inspect / play / pause / stop |
| F6 / F7 | Propose seek −5 s / +5 s |
| F8 | Review pending proposal; does not approve it |
| PageUp/PageDown | Scroll the log and wrapped review text |
| F9 | Cancel the local pending proposal |
| Escape | Cancel pending proposal and return to command mode |
| F10 / Ctrl-C | Exit and restore the terminal |

Function keys depend on terminal/OS mappings. Use the probe to observe what arrives. Fn is handled by the keyboard's firmware layers; this example does not require a standalone Fn event. Escape/F9 cancel local proposal state; neither is a physical emergency stop or proof that a remote job stopped.

## Paste, repeat and Unicode

Supported terminals use bracketed paste: a paste is inserted as one text payload, including when transport mode is active. Newlines and tabs become spaces. Oversized or timed-out bracketed paste is discarded through its closing marker. Ctrl-C exits an incomplete paste. On terminals without bracketed paste support, pasted lines may arrive as ordinary text and Enter events; they still cannot execute anything here.

Input is bounded to 2,048 code points, history to 50 entries and the visible log to 80 semantic messages. Known repeat events are guarded; identical pending media proposals coalesce. A short terminal debounce suppresses action bursts. Terminal input cannot reliably distinguish every held-key repeat from a second deliberate press. No hold-to-authorize or release-to-stop guarantee is provided. Editing is by Unicode code point; complex grapheme/emoji cursor behavior and terminal cell widths remain terminal-dependent.

## Optional local event record

```sh
python3 examples/pi500-keyboard/console.py --record ./pi500-session.jsonl
```

This exclusively creates a mode-0600 file; an existing path is rejected. Only proposals, previews and cancellations are recorded, not every keystroke or unfinished draft. Submitted text is included, so choose what to share. The file is bounded to 512 records / 1 MiB. A recording failure is shown and recording stops while editing continues.

Every record says `provider: unbound` and `execution: not_started`. Sequence numbers identify local records, not authenticated people, approvals or signed evidence. The format `ae.keyboard.event.v1` is a prototype application format, not a public MCP API.

## Replay and checks

```sh
python3 examples/pi500-keyboard/console.py --replay examples/pi500-keyboard/replay-example.jsonl
python3 -m unittest discover -s examples/pi500-keyboard/tests -v
```

Replay consumes normalized JSONL data through the same reducer. It never evaluates Python or shell text. Limits: 4,096 events, 16 KiB per input line, 2,048 text code points per event. Replay fixtures and semantic recording files are different formats; a semantic log is not a replay script.

The tests include real Linux pseudo-terminals: Unicode submission, bracketed paste, function keys, resize during incomplete paste, very small windows, normal exit and Ctrl-C terminal restoration. These test the software boundary, not a physical keyboard, arm64 build, media provider or FUSE mount.

## Implementation files

- `keyboard_core.py`: deterministic reducer and typed local actions.
- `terminal_io.py`: paste decoding, burst filtering, bounded replay and semantic records.
- `console.py`: curses UI, diagnostics and replay entry point.
- `tests/`: core, boundary and Linux pseudo-terminal checks.
- [First-principles design and build process](../../docs/pi500/BUILD_FROM_HERE.md).
- [Validation evidence](../../docs/pi500/VALIDATION.json).

**Many agents. One principal. A keystroke expresses intent; it does not create an execution grant.**
