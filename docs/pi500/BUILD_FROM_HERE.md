# Codex 🚧⌨️#buildfromhere · Pi 500

**Recorded 2026-12-05 · æ Studio / Agentic Environments · reference implementation v0.1**

## Purpose and current delivery

Make the Raspberry Pi 500 keyboard a first-class input surface for the Tiny916 workspace, beginning with a working, inspectable local controller. The [example](../../examples/pi500-keyboard/README.md) implements text editing, logical key normalization, command/transport modes, typed proposals, bounded local recording and deterministic replay.

The repository base inspected for this work is `48b359f59fb58b7d679594d42dadaa205fd2e62c` in MYaelMendez/moltcontextprotocol, a fork of OpenAI's mcpfs. The existing project exposes MCP resources/skills/tools through Linux filesystems. The new keyboard example is independent of the Cargo workspace and does not silently dispatch into those tools.

## First principles: different layers have different jobs

| Layer | Responsibility | This milestone |
| --- | --- | --- |
| Physical key matrix and controller | Observe physical switches and apply firmware mapping/layers | Reuse the Pi keyboard; no firmware modification |
| USB HID and Linux input | Deliver device input to the operating system | Existing OS path; no raw-device grab |
| OS/desktop/console layout | Convert key positions and modifiers into text and logical actions | Respect the user's layout and UTF-8 locale |
| Focused terminal adapter | Decode text, recognized key sequences and bracketed paste | Implemented with curses `get_wch` |
| Deterministic input reducer | Edit text, preserve history and produce bounded typed proposals | Implemented and unit-tested |
| Media capability provider | Resolve an asset/session and perform permitted work | Unbound; next integration |
| Authority and result verification | Check grants and distinguish proposal, start, completion and failure | No execution grant or completed-media claim in this prototype |

The conceptual path is physical switches through firmware/HID/Linux/layout to terminal text and logical events. The Python application directly observes only the final terminal interface. It does not infer hardware key release, USB origin, compositor focus events or human identity from that stream.

## Pi 500 facts that constrain the design

The official documentation lists 78, 79 or 83 membrane keys by region, key remapping and a dedicated power key for Pi 500. Mechanical keys and RGB customization are Pi 500+ features [S1]. The official configurator identifies Pi 500 as USB `2e8a:0010` and Pi 500+ as `2e8a:0011` [S2].

Fn switches firmware mapping layers by default; consume the resulting logical key rather than inventing a standalone Fn event [S1]. Text follows the OS-selected layout. Keep firmware keymaps, OS layout and application shortcuts separate. Ordinary focused-terminal input does not require firmware flashing, unlocking a configurator or administrative input-device access.

Linux evdev exposes key press/release/repeat as values 1/0/2 [S3]. Curses instead receives Unicode strings or recognized special-key integers [S4]. Therefore this implementation can guard explicitly marked repeat events and debounce bursts, but cannot promise reliable release detection or physical hold controls.

## Architecture decisions and rationale

1. **Python standard library first.** This makes the input foundation runnable independently of the Rust/FUSE toolchain and easy to inspect on Raspberry Pi OS. Rust/C adapters remain possible behind the same logical boundary after a measured need.
2. **Focused application input.** No global keyboard listener, device grab, daemon, startup hook or root permission is needed.
3. **Text and transport are explicit modes.** In command mode, ordinary letters and spaces are text; `q` does not quit. Transport uses explicit play/pause requests instead of guessing player state.
4. **A proposal is the concrete result.** Enter prepares intent; function keys produce named requests; F8 reviews. Provider binding and execution authority require a later, independently tested layer.
5. **Bounded state.** Input/history/log/replay/records have documented limits; opt-in records exclude raw keystrokes and unfinished text.
6. **Keep upstream integration small.** No Cargo dependency, existing MCP transport, mount example or upstream license file is changed by this prototype.

The new media names are internal proposals. `media.seek_relative` is a keyboard-side request that a future adapter must resolve against confirmed player state and translate into the existing `media.seek(positionUs)` contract. It must not invent a player/session or silently assume an asset. `media.stop` also needs an explicit provider contract. The current empty argument objects on inspect/play/pause/stop make the unbound state visible; they are not sufficient execution requests.

## Build process preserved for reuse

1. Read the repository tree, pinned README/Cargo configuration and applicable instructions; no AGENTS.md was present in the inspected tree.
2. Verify Pi 500 versus Pi 500+ features and Linux/terminal semantics against primary sources.
3. Separate a pure reducer from terminal-specific input and rendering.
4. Implement semantic recording/replay without introducing an executor or shell escape.
5. Test invariants and the actual curses frontend through Linux pseudo-terminals.
6. Independently review input boundaries. Corrected issues included mode-sensitive Tab debounce, unsupported escape-sequence tails and resize events during incomplete paste.
7. Save source, tests, evidence and this handoff on a reviewable feature branch. A Git commit/PR records delivery; it is not a passed physical-device test.

Engineers can reuse the reducer with a later graphical frontend by supplying normalized events. Entrepreneurs can use the console to evaluate typing, transport-mode comprehension and proposal review with operators. This milestone supports an input-workflow demonstration; it does not establish functioning media control or a finished cinema product.

## Next bounded assignment: PI500-01

Run the checked-in console as an ordinary user on an actual Pi 500. Save the `--doctor` result and a concise manual test record with OS/Python/terminal/locale and regional keyboard layout. Do not infer a passed test merely from recognizing a USB ID.

| Gate | Observable result required |
| --- | --- |
| Text/layout | `Yael Méndez >_æ:` and normal punctuation survive entry and submission |
| Editing/history | Arrow/Home/End/Delete/Backspace and draft restoration match the guide |
| Firmware-layer keys | Record which physical Fn combinations produce the expected logical keys |
| Modes/repetition | Text stays text; held keys remain bounded; repeated empty Enter does not add proposals |
| Paste | Supported-terminal bracketed multiline paste remains one text insertion |
| Focus | Typing into another application is not collected by this focused terminal |
| Layout | Narrow/portrait and short terminal sizes remain usable; review is scrollable |
| Lifecycle | Normal exit, Ctrl-C and terminal resize leave shell echo/input usable |
| Disconnected operation | Editing and local review work without network or MCP mounts |

After PI500-01, **PI500-02** may bind one local read-only media-inspection provider with explicit asset selection, typed metadata and truthful status. Keep the first native Android Tiny player independent of this workstation experiment. FUSE/virtio-fs integration and Raspberry Pi mcpfs build qualification are separate work items.

For future render jobs, enforce authority in the provider/broker, use asynchronous job IDs, distinguish cancellation requested from cancellation confirmed, and verify output before recording completion. A filesystem mount marked read-only can still expose executable MCP tools [S5].

## Source register

- **S1:** [Raspberry Pi keyboard computers](https://www.raspberrypi.com/documentation/computers/keyboard-computers.html).
- **S2:** [Official keyboard configurator](https://github.com/raspberrypi/rpi-keyboard-config).
- **S3:** [Linux input event codes](https://www.kernel.org/doc/html/latest/input/event-codes.html).
- **S4:** [Python curses reference](https://docs.python.org/3/library/curses.html).
- **S5:** [Pinned mcpfs README](https://github.com/MYaelMendez/moltcontextprotocol/blob/48b359f59fb58b7d679594d42dadaa205fd2e62c/README.md).

**Many agents. One principal. Context may propagate; authority does not.**
