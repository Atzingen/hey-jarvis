# Technical reference (English)

For installation and the current routing flow, start with the [main guide](../README.md) ([em português](../README.pt-BR.md)). This page retains the detailed audio, desktop, robot and configuration reference. Release history: [CHANGELOG.md](../CHANGELOG.md).

## Features

| | |
|---|---|
| **Wake word, always on** | openWakeWord (`hey jarvis`, ~2 % CPU). Nothing leaves the machine until you wake it. Push-to-talk keybinding too. |
| **Natural turns** | Speech is captured by a VAD: it records while you talk and stops after ~1.2 s of silence — no fixed recording window. |
| **Conversation, not commands** | After every answer a 20 s follow-up window opens; just keep talking. Previous exchanges go to the model as context. |
| **Barge-in** | Talk over Jarvis while it thinks or speaks: it stops, listens, and chains what you said. An energy gate keeps it from interrupting itself through the speakers. |
| **The model decides** | No keyword parsing. The model receives an *action protocol* (open project, open app, sleep, end conversation) and emits markers the launcher executes; anything else about the machine it does itself. |
| **Machine access, with your consent** | Answers about your system come from real commands — but by default (`system_access = "ask"`) the model runs sandboxed and every action that changes something opens a window showing the **exact command** for you to allow or deny. `full` (no sandbox, no prompts) and `off` (knowledge-only) are opt-in. |
| **Optional routing** | `agent` (subscription, default), `assistant` (initial API model), `jev`, or `local` (optional CPU classifier). No magic phrase changes models. See the [routing guide](../README.md#optional-routing). |
| **Live window** | A floating window shows the phase (listening / recording / thinking / answering / your turn, with countdown), the conversation with speaker labels, live speech-to-text, and what the model is doing while you wait. |
| **Never silent while it works** | Every few seconds without speech, Jarvis says one short sentence about what the model is doing right now (*"I'm counting the Docker containers."*). A small local model (Ollama) or the OpenAI API writes it from the CLI's live events; the model itself or fixed phrases are the fallbacks. |
| **Long tasks don't die** | Long tasks open the same native session in a normal terminal with keyboard input. Older CLIs retain their progress viewer. |
| **Speech-to-text, your choice** | Local faster-whisper (large-v3-turbo on CUDA, small on CPU), optional local Nemotron streaming ASR, or OpenAI Realtime (`gpt-live-transcribe`); the last two show live provisional text. A personal vocabulary biases the spelling of names and jargon. Automatic fallback to local Whisper. |
| **Settings UI** | `jarvis config` — a terminal screen with everything: main options up top, advanced folded, profiles, defaults. Also a scriptable CLI. |
| **Bilingual** | en / pt-BR: voice, recognition, prompts, window, settings screen, bar panel. |
| **Dictation** | `Ctrl+Shift+K`: speak, press again, the text is pasted into the active window (and lands on top of the clipboard history). Optionally the confirmed phrases are written *while* you speak (`dictation_live`). Live transcript + waveform in the window; optional local polish (Ollama) for punctuation and hesitations. Same mic, same STT, same window as the assistant. |
| **A face, if you want one** | Plug in a [Picoh](https://www.ohbot.co.uk/picoh.html) (the Ohbot robot head) and it becomes Jarvis's face: base colour per phase (green listening, amber thinking, red asking for consent, blue answering), mouth moving in sync with the voice, eyes that wander while the model works and always stay dim. Auto-detected on USB, nothing to configure — and entirely optional: without the robot nothing changes. |
| **Bar widget** | Omarchy shell plugin: brain icon in the theme accent when active, a tooltip on hover and a panel in cards on click — state + on/off switch, config chips, voice guide, dictation (with a start/stop button and live recording state), keybindings, icon actions (power, pause, dictate, logs, settings, install). |

---

## How a conversation works

```
"hey jarvis"  ──►  greeting  ──►  you talk … 1.2 s silence  ──►  speech-to-text
                                                                       │
                     ┌─────────────────────────────────────────────────┘
                     ▼
              configured subscription agent or optional response API
              gets: system prompt + action protocol + machine notes + last exchanges
                     │
        ┌────────────┼───────────────────────────────┐
        ▼            ▼                               ▼
   spoken answer   markers → launcher executes     anything else about the machine
   (Piper TTS)     <<ABRIR_PROJETO: x>> dev layout  → the model runs it itself
                   <<ABRIR_APP: x>>     launch app
                   <<DORMIR>>           suspend
                   <<FIM>>              end conversation
                     │
                     ▼
        20 s follow-up window — keep talking, or say goodbye, or stay silent
```

Things you can say (any phrasing works — these are examples):

| You say | What happens |
|---|---|
| "how many Docker containers are running?" | the model runs `docker ps` and answers with the number |
| "open a terminal on workspace 1" | the model does it (`omarchy-launch-terminal`, `hyprctl dispatch …`) and confirms |
| "let's work on hey-jarvis" / "abre o projeto iaprev" | `<<ABRIR_PROJETO>>` → 2×2 Alacritty grid + VS Code + Chrome for `~/Desktop/dev/<project>` |
| "open btop" / "abre o Chrome" | `<<ABRIR_APP>>` → launches the installed app (TUIs float like Omarchy's own) |
| "Compare Postgres and SQLite for this application." | Configured agent, or an optional router-selected profile |
| "go to sleep" / "pode dormir" | `<<DORMIR>>` → `systemctl suspend` |
| "that's all, thanks" / "fecha essa conversa" | `<<FIM>>` → goodbye, conversation closes |
| *talk while it is answering* | it stops and listens (barge-in) |
| **"pause"** / **"fim"** (single word) | the only two local hard commands: mute / end |

Data-heavy answers (weather for the week, rankings) are spoken as a summary; the full detail — after a `---` line in the model's reply — is shown only in the window.

While the model works you are not left in silence: after `narration_interval_quick` seconds (8 by default) without anything spoken, Jarvis says one short first-person sentence about what is going on, built from the CLI's streaming events (commands run, reasoning). Who writes the sentence depends on `narration`: `auto` (default) picks a local Ollama model when Ollama answers, the configured model is installed and there is a CUDA GPU, else the OpenAI API when a key is set, else fixed phrases ("reading a file", "running a command", "still thinking about it"). `self` asks the main model to write its own progress lines instead. Each sentence is only spoken when there is something new, never repeats the previous one, is cut the moment the answer arrives, and can be talked over like any other speech. The log shows every line as `[narr] ▶ …`.

---

## Install

**As an Omarchy plugin** (Omarchy 4+, recommended):

```bash
omarchy plugin add https://github.com/Atzingen/hey-jarvis --enable
```

This installs the bar widget. Click the icon → **Install** runs `install.sh` in a terminal, which sets up the voice service:

1. system packages if missing (`portaudio`, `pipewire-pulse`, a terminal);
2. a dedicated Python venv at `~/.local/share/jarvis/venv` with `requirements.lock` (complete transitive set, sha256-pinned, `pip --require-hashes --no-deps`; + CUDA wheels from `requirements-gpu.lock` when an NVIDIA GPU is detected);
3. Piper voices for en-US and pt-BR into `~/.local/share/piper-voices`;
4. the scripts into `~/.local/bin`;
5. the `voice-launcher.service` user unit, enabled and started.

**Manually** (any Hyprland setup):

```bash
git clone https://github.com/Atzingen/hey-jarvis.git && cd hey-jarvis
bash install.sh
```

After a `git pull`, `bash install.sh --update` re-copies the scripts and restarts the service.

### Uninstall

```bash
bash install.sh --uninstall            # stops the service and model scopes, removes scripts, unit and ~/.local/share/jarvis
bash install.sh --uninstall --purge    # also removes ~/.config/jarvis (settings, profiles) and the Piper voices
omarchy plugin remove atzingen.jarvis  # removes the bar widget
```

Nothing is written outside `~/.local/bin`, `~/.local/share/jarvis` (venv, panel app, Whisper weights, the model's working directory), `~/.local/share/piper-voices`, `~/.config/jarvis`, `~/.local/share/applications/jarvis.desktop`, `~/.config/systemd/user/voice-launcher.service` and, at runtime, `$XDG_RUNTIME_DIR`. Jarvis never edits your Hyprland or Omarchy configuration; the keybindings and the bar-accent hook are opt-in snippets you add yourself.

You also need the model CLIs you want to use: [Codex CLI](https://github.com/openai/codex) (`codex login`) or [Claude Code](https://code.claude.com/docs/en/overview) (`quick_provider = "claude"`). Only the selected CLI is required; both support subscription-only use.

---

## The bar widget

![Bar](../docs/screenshots/bar.png)

The panel is the screenshot at the top of this page.

The icon shows the service state — **󰧑** on (in the theme accent color), **󱍎** paused, **󱍄** off, **󰍬** (urgent color) while a dictation is being recorded. Hovering shows a one-line tooltip with the state; left-click opens the panel (click anywhere else to close it), right-click pauses for 30 minutes, middle-click starts/stops a dictation. The panel is organized in cards:

- **Hero** — state line (on / paused / off / recording, with "since HH:MM" or "back in N min") and an on/off switch (or **Install** when the service isn't set up yet);
- **Chips** — what it is running with right now: language, STT provider, subscription agent, routing mode;
- **Voice conversation** — the spoken-command guide;
- **Dictation** — the speech-to-text keys (`Ctrl+Shift+K` toggle, `Ctrl+Shift+L` push-to-talk, any other key cancels), the live state (ready / recording / Jarvis off) and a **Dictate now / Stop and paste** button;
- **Keybindings** — every shortcut as a key cap, plus the mouse actions on the icon;
- **Footer** — icon actions: power, pause 30 min, dictate, logs, settings.

Section colors derive from the theme accent (voice = accent, dictation and keys = the accent rotated on the hue wheel), so the panel follows every Omarchy theme. Panel texts follow the configured language.

### The same panel as an app — on any Linux

The exact same panel opens as a standalone window: **`jarvis app`**, or search for **Jarvis** in your application launcher (`install.sh` adds a desktop entry). It is the same `app/qs/PanelContent.qml` the bar popup renders — same cards, same colors, same **Dictate now / Stop and paste** button — hosted by whatever is available:

1. **quickshell** (Omarchy / Arch): renders the QML directly (`app/qs/shell.qml`);
2. **PySide6** (Ubuntu, Fedora, anywhere Qt runs — `pip install PySide6`): the same QML via `bin/jarvis-panel.py`;
3. **no Qt at all**: a terminal (curses) rendition of the panel, pure stdlib (`bin/jarvis-app.py`).

Outside the Omarchy shell there is no theme to follow, so the standalone window uses a fixed dark palette (`app/qs/Commons/`).

![Jarvis standalone window](../docs/screenshots/app.png)

## The conversation window

![Conversation window while the model works](../docs/screenshots/window-thinking.png)

![Dictation in the same window](../docs/screenshots/window-dictation.png)

A window opens the moment a conversation starts and stays until it ends. With `window_style = auto` (the default) it is the **graphic window**: quickshell renders it on Omarchy (a layer-shell surface at the top of the focused monitor, in the colours of the current theme — no Hyprland rule needed), PySide6 renders the same QML anywhere else, and where neither exists the **terminal viewer** (alacritty + `jarvis-window.py`) takes over. `window_style = graphic` or `terminal` forces one.

- **Jarvis's face** on the left (`app/qs/assets/robot.png`, which swells a little with the voice and sways while the model works) inside a **ring of radial bars** that rises with what Jarvis is saying (the same speech envelope that moves the Picoh's mouth), breathes while listening, spins while thinking and pulses in the urgent colour while waiting for an authorization;
- **badge** with the current phase — LISTENING / RECORDING / TRANSCRIBING / THINKING / ANSWERING / YOUR TURN (with a countdown) / IN TERMINAL;
- the **conversation** as bubbles per speaker (yours on the right, Jarvis's with the model label), most recent at the bottom;
- while recording with the OpenAI backend, **your words appear as you speak** (provisional text);
- an **activity strip** at the bottom: what the model is doing right now (`running: docker ps …`, `thinking: …`), so waiting never feels dead;
- **hints** for the phase (talk over me, ask to end, `q` closes).

The terminal viewer shows the same information as text blocks. In both, `q` or `Esc` (or the `✕`) ends the conversation, and the dictation window is the same window in dictation mode (live transcript + waveform).

---

## Settings

![Settings screen](../docs/screenshots/settings-en.png)

Everything is configurable, three ways:

- **`jarvis config`** (also the **Settings** button in the bar panel): a terminal screen. *Main* options on top, *Advanced* collapsed below (Enter expands). `←/→`/Enter cycles options or edits a value, `d` resets one key, `D` resets everything, `s` saves and restarts the service, `p` saves the current values as a named profile, `o` loads a profile, `e` opens the file in `$EDITOR`, `q`/Esc quits (asks to save if there are pending changes). Changed values are marked `*`; the footer explains the selected item and its default.
- **CLI**: `jarvis config show | get <key> | set <key> <value> | reset [<key>] | path` — validated (choices, min/max), secrets masked.
- **The file**: `~/.config/jarvis/config.toml` (mode 0600). Only the keys you changed are written; each is documented inline. Anything missing uses the built-in default.

### Main settings

| Key | Default | What |
|---|---|---|
| `language` | `en` | `en` or `pt-BR` — voice, recognition language, prompts, window and settings texts |
| `wake_word_enabled` | `true` | `false` = hotkeys-only mode: the mic stays closed while idle; push-to-talk (`Ctrl+Shift+J` or `Ctrl+Shift+H`) and dictation (`Ctrl+Shift+K/L`) still open it on demand. `jarvis wake` toggles it live |
| `wake_word` | `hey_jarvis` | openWakeWord model: `hey_jarvis`, `alexa`, `hey_mycroft`, `hey_rhasspy` |
| `wake_threshold` | `0.5` | wake score threshold (lower = more sensitive) |
| `stt_provider` | `auto` | `auto` / `local` / `nemotron` / `openai` — see [Speech-to-text](#speech-to-text-local-nemotron-or-openai) |
| `stt_vocabulary` | `""` | personal vocabulary, one term per line (commas also separate), at most 100 entries; empty = built-in terms + project names. See [Personal vocabulary](#personal-vocabulary) |
| `stt_vocabulary_enabled` | `true` | `false` sends no vocabulary hints to any recognizer, without erasing the list |
| `openai_api_key` | `""` | key for the `openai` STT backend (empty = `OPENAI_API_KEY` env) |
| `end_silence_seconds` | `1.2` | continuous silence that ends your turn — raise it if it cuts you off |
| `followup_seconds` | `20.0` | listening window after each answer, no wake word needed |
| `quick_provider` | `codex` | fast path: `codex` (Codex CLI) or `claude` (Claude Code CLI) |
| `system_access` | `ask` | `ask` = sandboxed, each consequential action needs your OK in a window showing the exact command; `full` = no sandbox / no approvals (`--dangerously-*`); `off` = knowledge-only. See [Models and machine access](#models-and-machine-access) |
| `codex_model` / `codex_effort` | `""` / `low` | Codex model (empty = CLI default; the settings screen cycles the known ones — `gpt-6-astra`, `gpt-6-sol`… — and accepts any name) and reasoning effort |
| `codex_fast` | `true` | Codex fast mode (`service_tier=fast`) |
| `claude_fast` | `false` | Claude Code fast mode (`fastMode` in the settings Jarvis passes); Claude bills it as extra usage, and without credits it falls back to normal speed |
| `claude_quick_model` / `claude_quick_effort` | `sonnet` / `low` | fast path when `quick_provider = "claude"` |
| `routing_mode` / `api_provider` | `agent` / `none` | Subscription-first defaults. Optional routing and response API require explicit configuration. |
| `agent_strong_model` / `agent_strong_effort` | empty / empty | Optional high-complexity profile, same agent provider |
| `voice` | `auto` | Piper voice; `auto` = the language default (`en_US-lessac-medium` / `pt_BR-faber-medium`) |
| `voice_length_scale` | `1.15` | speech speed (>1 slower) |
| `greeting` | `""` | spoken on wake; empty = language default (*"What shall we work on, sir?"*) |
| `address` | `""` | how Jarvis addresses you in every fixed phrase and in the system prompt (*sir*, *boss*, a name…); empty = `sir` / `senhor` by language. The model is told to use only this and never your name |
| `window_enabled` | `true` | the conversation window |
| `window_style` | `auto` | `auto` = graphic (quickshell, else PySide6) with the face and the voice ring, terminal where there is no Qt; `graphic`; `terminal` |
| `picoh` | `auto` | Picoh robot as the face: `auto` looks for it on USB, `off` never does |
| `dictation_window` | `true` | live transcript + audio meter while dictating |
| `dictation_output` | `paste` | `paste` (clipboard + Ctrl+V into the active window) / `type` / `clipboard` |
| `dictation_live` | `false` | write each confirmed phrase into the active window at the pauses while you speak; provisional words show in the window with `nemotron` or `openai`. Skips the polish pass and the final paste |
| `dictation_duck` | `0.5` | multiplies the system volume while a toggle dictation records (1 = leave it alone); push-to-talk does not duck |
| `dictation_polish` / `dictation_polish_model` | `false` / `gemma3:4b` | optional Ollama pass for punctuation/hesitations |
| `narration` | `auto` | progress narration while the model works: `auto` (Ollama+GPU → `local`; else key → `openai`; else `templates`), `local`, `openai`, `self` (the main model narrates), `templates`, `off` |

### Advanced settings

| Key | Default | What |
|---|---|---|
| `whisper_model` | `auto` | `auto` = `large-v3-turbo` on GPU, `small` on CPU; or any faster-whisper size |
| `whisper_device` | `auto` | `auto` / `cuda` / `cpu` |
| `openai_stt_model` | `gpt-live-transcribe` | or `gpt-realtime-whisper`, `gpt-4o-transcribe`, `gpt-4o-mini-transcribe` |
| `nemotron_device` | `auto` | `auto` / `cpu` / `cuda` / `metal` for the optional Nemotron server |
| `nemotron_vocabulary_boost` | `0.5` | strength of the vocabulary hints in Nemotron; 0 turns them off, high values can insert words that were not said |
| `vad_speech_threshold` | `0.5` | silero probability to count a frame as speech |
| `first_speech_wait_seconds` | `6.0` | how long to wait for you to start after the greeting |
| `max_utterance_seconds` | `45.0` | hard cap per utterance |
| `preroll_chunks` | `6` | 80 ms chunks kept from before speech onset |
| `max_history_exchanges` | `4` | previous exchanges sent as context |
| `handoff_seconds_quick` | `45` | Opens the same native session in a terminal; legacy mode uses its progress viewer. When the native session finishes later, Jarvis speaks the answer at the next pause (start of a listening window or while waiting for the wake word) |
| `handoff_max_minutes` | `30` | maximum active turn duration, including after terminal handoff; idle sessions remain available |
| `narration_interval_quick` | `8` | Seconds of silence before a progress sentence (3–60) |
| `narration_first_seconds` | `3` | Shortest wait before the first progress sentence, which is spoken as soon as the model starts acting (runs a command, reads something); later ones follow `narration_interval_quick` |
| `agent_session_max_hours` | `12` | A native session older than this is stopped and the next conversation opens a new one; it is also replaced when the system prompt or the context file change |
| `narration_local_model` | `gemma3:4b` | Ollama model that writes the sentence (`narration = local`/`auto`) |
| `narration_openai_model` | `gpt-5.4-nano` | Responses API model for `narration = openai` (uses `openai_api_key`) |
| `system_prompt` | `""` | style instructions; empty = language default (edit in `$EDITOR`) |
| `context_file` | `~/.config/jarvis/contexto.md` | personal context appended to the system prompt when the model has computer access (`full` or `ask`); a missing file changes nothing |
| `barge_min_rms` | `0.012` | energy floor for your speech to count as an interruption |
| `tts_bleed_factor` | `1.5` | speech must exceed N× the TTS bleed measured on the mic |
| `barge_tts_warmup_frames` | `4` | frames calibrating the bleed at the start of each TTS |
| `barge_hits_tts` / `barge_hits_idle` | `3/4` / `2/3` | N of the last M frames with speech to trigger |
| `interrupt_threshold_boost` | `0.2` | extra wake threshold during the answer (TTS false positives) |
| `barge_debug` | `true` | log `[barge] rms/gate/vad` once a second while busy |
| `dictation_max_seconds` | `600` | recording cap for a dictation |
| `dev_dir` | `~/Desktop/dev` | where "open project X" looks |
| `layout_script` | `~/.local/bin/dev-layout` | run as `<script> <project>` |
| `picoh_port` | `""` | serial port of the Picoh (`""` = probe every USB serial port with the handshake) |
| `log_transcripts` | `false` | write what you said, dictated and the answer into the journal; off = sizes and timings only |

### Profiles

`p` in the settings screen saves the current values as `~/.config/jarvis/profiles/<name>.toml`; `o` loads one (then `s` to apply). Useful for "quiet office" vs "home speakers", or en vs pt-BR setups.

---

## Dictation

Jarvis doubles as a speech-to-text tool for any window — the same microphone, STT backend, hotwords and window, no second daemon or second Whisper copy in VRAM.

- **Toggle** (`Ctrl+Shift+K`): press, talk, press again → the text is transcribed, optionally polished, copied to the clipboard (top of Omarchy's clipboard history) and **pasted into the active window** (`Ctrl+V`, or `Ctrl+Shift+V` when the active window is a terminal). While recording, any other key cancels.
- **Push-to-talk** (`Ctrl+Shift+L`): hold to talk, release to paste.
- **Skip polishing** (`Esc`): while the local model is polishing, stops that pass and delivers the **entire raw transcript** according to `dictation_output`. The raw transcript is already in the clipboard before polishing starts. A late model result cannot replace it. Outside polishing, Esc keeps its normal behavior. The global Esc shortcut requires the supplied Hyprland bindings; on other desktops, use Esc in the dictation window or `jarvis dictate skip`.
- The window shows the **live transcript** (with the OpenAI backend the words appear as you speak) and a tall, scrolling **audio waveform** (mirrored around its axis, auto-gain so quiet speech still fills it), then the phase: TRANSCRIBING → POLISHING → PASTED.
- If Jarvis is in a conversation when you press the key, the conversation yields the microphone to dictation.
- **Write while dictating** (`dictation_live = true`): at every pause of about 0.8 s the confirmed phrase is inserted into the window that was active when you started (`paste` pastes each phrase, `type` types it). Insertion waits until Ctrl, Shift, Alt and Super are released, and stops for good if the key state can't be read, keys stay down for 10 s, or the active window changes — the full transcript still lands on the clipboard at the end, with no second paste and no polish pass. Prefer the toggle (`Ctrl+Shift+K`) for this; holding `Ctrl+Shift+L` delays the insertion.
- While a toggle dictation records, other audio is lowered by `dictation_duck` (0.5 by default; 1 leaves it alone) and restored when you stop.

To always deliver the raw transcript, turn off **Polish text with AI after dictation** in `jarvis config` → Dictation (or run `jarvis config set dictation_polish false`, then `systemctl --user restart voice-launcher.service`).

Settings (`jarvis config` → Dictation): `dictation_output` = `paste` / `type` (types the text with `wtype`) / `clipboard` (copy only); `dictation_polish` (off by default) runs the transcript through a local Ollama model (`dictation_polish_model`, default `gemma3:4b`) that only fixes punctuation and removes hesitations — it never rewrites, and falls back to the raw text if the output looks wrong or Ollama is unavailable; `dictation_window` shows/hides the window; `dictation_max_seconds` (advanced) caps a recording.

CLI: `jarvis dictate toggle | start | stop | cancel | skip` — this is what the keybindings call (`integrations/hypr-bindings.lua`). Requires `wl-clipboard` and `wtype`.

---

## The Picoh robot

[Picoh](https://www.ohbot.co.uk/picoh.html) is a small robot head (Raspberry Pi Pico inside, USB serial) with a motorised mouth and head, LED-matrix eyes and an RGB base. With `picoh = auto` (the default) Jarvis looks for it on every USB serial port with the same handshake the official library uses (`v` → `v2`) and, when found, drives it as its face:

| Phase | Base colour | Eyes / head |
|---|---|---|
| listening (waiting for you) | green | glasses, head slightly up |
| recording (you are talking) | lime, pulsing fast | glasses, attentive |
| transcribing | cyan | square eyes |
| thinking | amber, breathing | small pupils wandering up-left/up-right |
| asking for consent | red, blinking | angry eyes |
| answering | blue-violet | heart eyes, **mouth opens with the voice** (bottom lip follows the volume envelope of the Piper audio, 20 Hz), small nods on loud syllables |
| your turn again (follow-up) | teal | glasses |
| handed off to a terminal | purple, breathing | sunglasses |
| dictation | cyan, pulsing → heart (pasted) / sad (cancelled) | glasses |
| idle | off, dim round eyes | occasional blink |

The eye LEDs stay in a low brightness band in every phase (`MAX_BRIGHT` in `bin/jarvis_picoh.py`); phases that share an eye shape are told apart by the base colour.

The mouth also moves for the greeting and for the progress narration while the model works — anything Jarvis says out loud. The robot is a spectator of the same files the conversation window watches: `jarvis-state.json` (phase) plus `jarvis-tts.json` (the volume envelope written by `tts()` right when playback starts). `bin/jarvis_picoh.py` is the daemon (launched by the voice service, exits with it); if the robot is unplugged it just waits for a serial port to appear and reconnects. A Pico that does not answer the handshake (still booting, port busy) is tried again every 30 s for 5 minutes. Nothing in the service depends on it.

- `jarvis picoh probe` — which serial ports exist and whether one answered as a Picoh.
- `jarvis picoh demo` — walks through the phases on the robot (`jarvis picoh fake` prints the serial commands instead, no robot needed).
- `jarvis picoh reset` — lights off, eyes default, motors released.
- Serial access without root: `install.sh` asks (`[y/N]`, or pass `--picoh-udev`) before installing `integrations/60-jarvis-picoh.rules` (udev `uaccess` for Pico and CH340 boards) — the only root-owned file it can touch; any other answer, or a non-interactive run, just prints the command. Other serial boards on the machine are probed once (a board with auto-reset on DTR will reboot at that moment); pin `picoh_port` in the advanced settings to avoid that.

---

## Speech-to-text: local, Nemotron or OpenAI

`stt_provider` picks how your speech becomes text. Every backend sits behind the same interface (`bin/jarvis_stt.py`), so the rest of the pipeline doesn't care.

| Provider | What it does | When |
|---|---|---|
| `local` | faster-whisper on the machine. NVIDIA GPU: `large-v3-turbo` fp16 — ~0.1 s for 10 s of speech on an RTX 4090. CPU: `small` int8 — ~1.5 s on a desktop, 3–5 s on a laptop. No key, no network, offline. Project and app names are passed as `hotwords`. | default; always the fallback |
| `openai` | OpenAI Realtime API (`gpt-live-transcribe`, WebSocket): audio streams while you talk, **provisional text shows live in the window**, final transcript on commit. Project names as `keywords`. If the API fails (no network, bad key, no credits, timeout) the buffered audio is transcribed locally — you never lose an utterance. Billed separately by the API provider; consult its current pricing. | machines without a GPU, or when you want live text |
| `nemotron` | NVIDIA Nemotron 3.5 ASR 0.6B (Q8_0) through NeMo-Speech.cpp, on the machine: streaming, **provisional text while you talk**, no key. A separate, explicit install (`jarvis stt install-nemotron`, ~707 MiB, pinned versions and SHA-256); `nemotron_device` picks `cpu`, `cuda` or `metal`. The server listens on loopback only, with a per-process token, and stops with the service. | when you want live text without sending audio out |
| `auto` | GPU present → `local`; no GPU and a key → `openai`; else `local` on CPU. Never selects `nemotron`. | default value |

```bash
jarvis config set openai_api_key sk-...      # or export OPENAI_API_KEY in the service environment
jarvis config set stt_provider openai
voice-launcher --stt local                   # one-off override for a run
```

The API session is opened the moment Jarvis starts listening, so the handshake overlaps with you starting to speak; only speech is sent (no silence, no greeting).

```bash
jarvis stt install-nemotron                  # or --device cpu
jarvis config set stt_provider nemotron
systemctl --user restart voice-launcher.service
```

If the chosen backend fails, the captured audio goes to local Whisper. Choosing Nemotron never falls back to a paid API.

### Personal vocabulary

`stt_vocabulary` (settings screen → Listening → Personal vocabulary) holds the names and jargon the recognizer tends to misspell — one per line, commas also separate, at most 100 entries. A non-empty list **replaces** the automatic one (built-in terms + project names in `dev_dir`); `stt_vocabulary_enabled = false` turns every hint off without erasing the list. The hints bias spelling during recognition; they are not text substitutions and not a memory of the assistant.

| Backend | How the vocabulary is used |
|---|---|
| `nemotron` | `speech_contexts` before the audio; strength `nemotron_vocabulary_boost` (start at 0.5, 0 turns it off) |
| `openai` with `gpt-live-transcribe` | `keywords`, up to 100 unique entries; other OpenAI models get no vocabulary. The terms are sent to OpenAI with the session configuration |
| `local` Whisper / fallback | `hotwords`, which faster-whisper truncates at 223 tokens |

A Nemotron install from before this support keeps transcribing but logs that the vocabulary needs the updated model: run `jarvis stt install-nemotron` again (nothing is downloaded at service start). Measurements: [docs/validation/stt-vocabulary-2026-10-02.md](validation/stt-vocabulary-2026-10-02.md).

---

## Models and machine access

The command examples below describe the **legacy** executor. Native sessions preserve the same permission boundary using a Codex app-server, a Claude background session with scoped hooks, or an OpenCode session with a generated config and a local consent plugin. See the [current routing and terminal guide](../README.md).

- **Fast path** — `quick_provider`: Codex CLI (`codex exec --json --ephemeral`, effort `codex_effort`, `service_tier=fast` when `codex_fast`), Claude Code (`claude -p --output-format stream-json`) or OpenCode CLI (`opencode run --format json`, requires **2.4.3 or newer**; the model comes from your OpenCode config when `opencode_model` is empty).
- **Optional routing** — `agent` is the default subscription path; `assistant`, `jev` and `local` can select the configured normal/strong profiles. Former magic phrases are ordinary text.
- **`system_access`** — how much the model may touch the machine. The model is told it is on your computer and must answer with *results*, not commands, and gets a short **machine cheat-sheet** (Omarchy 4: `omarchy-launch-terminal`, `hyprctl dispatch 'hl.dsp.focus({ workspace = "N" })'`, the `<<ABRIR_APP>>` marker for apps).

  | Mode | Claude Code | Codex CLI |
  |---|---|---|
  | **`ask`** (default) | `claude -p --restricted --tools "" --strict-mcp-config --permission-mode manual --no-session-persistence`: **no built-in tools at all** (no Bash, no Read/Write), none of your `~/.claude` settings, hooks or plugins, no bypass. | `codex exec --ignore-user-config --ignore-rules --sandbox read-only --disable shell_tool --disable unified_exec …`: no shell tool, none of your `~/.codex` config or MCP servers, no sub-agents, Codex's sandbox underneath. |
  | | Both get exactly **one tool**: `run(command)` from `bin/jarvis_consent_mcp.py`. Every call — reading a file included — opens the **authorization window** with the exact command line; it runs only after `y`, as `bash -c` in `~/.local/share/jarvis/workdir` with a minimal environment (no API keys), 60 s timeout, output capped at 64 KB, inside the model's own systemd scope. | |
  | `full` | `--dangerously-skip-permissions` (your own Claude Code, your own settings) | `--dangerously-bypass-approvals-and-sandbox` |
  | `off` | same restricted invocation, without the `run` tool | same, without the `run` tool |

  **OpenCode CLI** uses a generated config instead of flags: in `ask` every built-in action is denied and the only tool is the same `run(command)`; a local plugin checks each permission evaluation against the active turn and the exact session ID through `bin/jarvis_consent_bridge.py`. `full` keeps your own OpenCode config; `off` is `ask` without the consent tool. If the version, generated config, effective policies or plugin cannot be verified, `ask`/`off` refuse to start instead of degrading. Details and the minimum version are in [SECURITY.md](../SECURITY.md#model-machine-access-system_access).

  The **authorization window** (`bin/jarvis-consent.py`, a floating terminal) shows what you asked, the complete command (scroll with `j`/`k` when it doesn't fit — `y` only works once you've seen the end), the directory, and three keys: **`y`** allow once (Enter does *not* allow), `a` allow everything until this question is answered, `n`/Esc deny. No answer within 90 s = denied; talking over Jarvis or closing the conversation denies and closes any pending request. Jarvis says *"I need your authorization, sir"* when a request opens, and the conversation window switches to the **AUTHORIZATION** phase. `allow everything` is a short-lived grant for that one model call — revoked when the answer arrives, on cancel, on hand-off and at service start; nothing is ever remembered. Desktop actions (`<<ABRIR_APP>>`, `<<ABRIR_PROJETO>>`, `<<DORMIR>>`, `<<FIM>>`) only count as whole trailing lines of the answer, apps come only from installed desktop entries, and suspend only fires if *you* said sleep/suspend. Full details in [SECURITY.md](../SECURITY.md#model-machine-access-system_access).

  `full` is the 2.1 behaviour: the voice transcript (and anything the model reads) can drive machine actions with no confirmation. Enable it only if you trust everything that is said near the microphone: `jarvis config set system_access full`. Existing configs with `system_access = true/false` are read as `ask`/`off` (no silent bypass after an update). `full` is also the only mode in which the `dev-layout` terminals start `claude --dangerously-skip-permissions` (`DEV_LAYOUT_CLAUDE_ARGS`); otherwise they start plain `claude`.

  The mode is a choice field in the settings screen (`jarvis config`, or the Settings button on the bar panel) — no command needed — and the current value is shown as the **ACCESS** chip on the bar panel and in `jarvis app`.

  ![Settings screen — Computer access](../docs/screenshots/settings-system-access.png)
- In **legacy compatibility mode**, both CLIs use streaming JSON and `bin/jarvis_events.py` renders progress. Native mode uses Codex app-server events or scoped Claude hooks; the terminal attaches to the actual conversation.
- The same events feed `bin/jarvis_narrate.py`, the progress narration: the sentence comes from Ollama (`POST /api/generate`, `keep_alive 5m`, warmed up when the conversation starts) or the OpenAI Responses API, with a 3–4 s budget in a background thread; on timeout or a bad output (more than one line, over 140 characters, a marker, markdown) it falls back to the model's own last progress line and then to a fixed phrase. `python bin/jarvis_narrate.py status` shows what `auto` resolves to on this machine; `replay <events.jsonl> <codex|claude> [mode]` replays a recorded event file and prints what would be narrated, to tune prompt and cadence.
- Every subprocess Jarvis spawns — apps, windows, the model CLI — is launched in its own systemd scope (`uwsm-app` / `systemd-run --scope`), outside the service cgroup. Restarting `voice-launcher.service` never kills what it opened.

---

## Language

`language = "en"` or `"pt-BR"` changes, at once: the Piper voice (with `voice = "auto"`), the speech-recognition language (Whisper / OpenAI), the system prompt and action protocol sent to the model, the fixed spoken phrases (greeting, "thinking, sir", "I didn't catch that"…), the conversation window, the settings screen and the bar panel. The repository default is English; `jarvis config set language pt-BR` switches to Portuguese.

Custom `greeting`, `voice` or `system_prompt` values override the language defaults.

---

## The `jarvis` CLI

| Command | Effect |
|---|---|
| `jarvis on` / `off` / `toggle` / `toggle-notify` | control the service (`toggle-notify` also sends a notification) |
| `jarvis talk` | starts a conversation like the wake word; starts the service if needed, preserving the wake-word preference |
| `jarvis dictate skip` | stops polishing and delivers the raw transcript |
| `jarvis pause <dur>` / `pause-notify [dur]` | stop now, start again after `30s`, `45m`, `1h`, `2h30m`… |
| `jarvis wake on\|off\|toggle\|status` | just the wake-word listening: `off` keeps the service up with the **microphone closed** — push-to-talk and dictation still work (takes effect instantly, persists as `wake_word_enabled`) |
| `jarvis status` / `status-short` | JSON for bars (`{text, alt, class, tooltip}`, `alt` = on/off/paused) / `on`\|`off` |
| `jarvis app` | the panel as a window — quickshell → PySide6 → terminal fallback (also the **Jarvis** entry in the app launcher) |
| `jarvis log` | `journalctl --user -u voice-launcher -f` |
| `jarvis config` | settings screen (floating terminal) |
| `jarvis config show \| get \| set \| reset \| path` | scriptable settings |
| `jarvis picoh probe \| demo \| reset \| fake` | the Picoh robot: find it, walk through the phases, rest position, demo without a robot |
| `jarvis dictate toggle \| start \| stop \| cancel` | dictation, as called by the keybindings |
| `jarvis router status \| install-local` | routing state and the reason of the last decision / install the optional CPU classifier |
| `jarvis stt install-nemotron [--device cpu\|cuda\|metal] \| status` | install or inspect the optional Nemotron recognizer |
| `jarvis session status \| open \| stop <id>` | a native agent session: its state, attach a terminal to it, stop it |

Runtime overrides: `voice-launcher --test` (dry run: no layouts, no suspend), `--stt local|openai|auto`, `--whisper-model <size>`, `--wake-threshold 0.6`.

---

## Keybindings

`~/.config/hypr/bindings.lua` (Omarchy 4, Lua):

```lua
o.bind("CTRL + SHIFT + J", "Jarvis: talk now", "jarvis talk")
o.bind("CTRL + SHIFT + H", "Jarvis: push-to-talk", "jarvis talk")
o.bind("CTRL + ALT + SHIFT + J", "Jarvis: toggle wake-word listening", "jarvis wake toggle")
-- Full dictation bindings, including Esc during polishing: see integrations/hypr-bindings.lua
```

`Ctrl+Shift+J` calls Jarvis immediately, even if the service was stopped. `Ctrl+Shift+H` is an alias. `Ctrl+Alt+Shift+J` toggles only continuous wake-word listening; dictation and manual calls remain available. The panel and `jarvis off` still stop the whole service.

---

## Architecture

```
mic 16 kHz, 80 ms chunks ─► openWakeWord ─► (wake)
                                              │
                    ┌─────────────────────────┴──────────────────────────┐
                    │  conversation loop (voice-launcher.py)              │
                    │   greeting (Piper) → VAD capture → STT session      │
                    │   → model (Codex/Claude, streaming JSON)            │
                    │     ask mode: consent window per action             │
                    │   → actions (markers) → TTS → follow-up window      │
                    │  BargeInListener: wake word or speech over TTS      │
                    └───┬──────────────┬──────────────┬──────────────────┘
                        ▼              ▼              ▼
                 jarvis_stt.py   jarvis_events.py  $XDG_RUNTIME_DIR/jarvis-state.json ─► jarvis-window.py
                 local whisper   CLI events →                                (floating viewer)
                 or OpenAI RT    activity lines                     + jarvis-tts.json ─► jarvis_picoh.py
                                                                    (speech envelope)    (Picoh robot face)
```

- One thread reads the microphone at a time. The wake loop hands the stream to the conversation; during the busy phase the `BargeInListener` owns it.
- Barge-in gate: the TTS bleed level is calibrated on the first frames of each utterance and only ever updated from frames *below* the gate, so it never learns from your voice.
- The window is a plain file watcher: the launcher writes state, the viewer renders. No IPC to break.
- Consent works the same way (`bin/jarvis_consent.py`): a request is a JSON file in `$XDG_RUNTIME_DIR/jarvis-consent/`, the authorization window writes the decision next to it. The requester is always `jarvis_consent_mcp.py` (a stdio MCP server whose only tool, `run`, is the only tool the model has in `ask` mode — for Claude Code and for Codex alike); it also executes the command after `y`.
- Every model call runs in a named systemd scope (`jarvis-model-*.scope`). Cancelling a question stops the whole scope — the CLI, the commands it spawned, the consent server — and denies any open request.
- Config is a schema (`bin/jarvis_config.py: SETTINGS`) with defaults, labels, help, choices and limits — the TUI, the CLI and the TOML writer are all generated from it.

---

## Repository layout

```
hey-jarvis/
├── manifest.json               Omarchy shell plugin manifest (id atzingen.jarvis)
├── BarWidget.qml               the bar widget: icon + tooltip + click popup hosting PanelContent
├── app/qs/                     PanelContent.qml (THE panel, shared by popup and app),
│                               StatusPoller.qml, shell.qml (quickshell), main.qml (PySide6), qs shims
├── install.sh                  idempotent installer (env, voices, scripts, service)
├── bin/
│   ├── voice-launcher          wrapper (runs voice-launcher.py in the plugin's venv)
│   ├── voice-launcher.py       main loop: wake → capture → STT → model → actions → TTS
│   ├── jarvis                  CLI: on/off/pause/status/app/log/config
│   ├── jarvis_config.py        settings schema, defaults, TOML, profiles, CLI
│   ├── jarvis-config.py        settings screen (curses)
│   ├── jarvis_i18n.py          en / pt-BR strings, prompts, action protocol
│   ├── jarvis_stt.py           speech-to-text backends (local whisper / Nemotron / OpenAI Realtime), vocabulary
│   ├── jarvis_nemotron.py      optional Nemotron install and loopback server
│   ├── jarvis_dictation_stream.py  write-while-dictating: VAD segments, guarded insertion
│   ├── jarvis_routing.py       execution profiles, routing decisions, fallback
│   ├── jarvis_router_api.py / jarvis_router_jev.py / jarvis_router_local.py  optional routers
│   ├── jarvis-router.py        `jarvis router` CLI
│   ├── jarvis_conversation_routing.py  hands a request to a route, continuity, late answers
│   ├── jarvis_sessions.py      native session records, single submission, terminal attach, deadlines
│   ├── jarvis_agent_codex.py / jarvis_agent_claude.py / jarvis_agent_policy.py  native CLI sessions, system prompt
│   ├── jarvis_http.py          bounded HTTP child for the optional APIs
│   ├── jarvis_events.py        streaming events of the model CLIs → activity lines
│   ├── jarvis_narrate.py       progress narration while the model works (Ollama / OpenAI / self / templates)
│   ├── jarvis_picoh.py         Picoh robot daemon: phase → colour/eyes/head, speech envelope → mouth
│   ├── jarvis_dictate.py       dictation: polish (Ollama), paste into the active window, level meter
│   ├── jarvis_consent.py       consent requests/decisions (files in $XDG_RUNTIME_DIR/jarvis-consent)
│   ├── jarvis-consent.py       authorization window: exact command, y / a / n
│   ├── jarvis_consent_mcp.py   stdio MCP server: the `run` tool (the model's only tool in ask mode)
│   ├── jarvis-window.py        conversation window: terminal viewer
│   ├── jarvis-conversation.py  conversation window via PySide6 (same QML as the quickshell one, for non-Omarchy distros)
│   ├── jarvis-panel.py         `jarvis app` via PySide6 (same QML, for non-Omarchy distros)
│   ├── jarvis-app.py           `jarvis app` fallback: the panel as a terminal (curses) screen
│   └── dev-layout              Hyprland dev layout (2×2 terminals + VS Code + browser)
├── systemd/voice-launcher.service
├── integrations/
│   ├── hypr-bindings.lua       keybinding snippet (Lua + classic)
│   ├── jarvis.desktop          desktop entry template (Jarvis in the app launcher)
│   ├── 60-jarvis-picoh.rules   udev rule: serial access to the Picoh without root
│   └── waybar/                 waybar module (for non-Omarchy Hyprland setups)
├── scripts/                    install-router-local.sh, evaluate-routing.py
├── tests/                      Python unit tests + QML tests (see Development in the README)
├── docs/                       this reference, screenshots, validation records, bar-active-accent hook
├── requirements.txt            direct Python deps (input for the lock)
├── requirements.lock           full transitive set with sha256 hashes (what install.sh installs)
├── requirements-gpu.txt/.lock  optional cuBLAS/cuDNN wheels for CUDA whisper
├── requirements-overrides.txt  uv override used when regenerating the locks
├── requirements-router-local.txt/.lock  optional CPU classifier environment (not installed by install.sh)
└── LICENSE                     MIT
```

---

## Requirements

- Arch Linux with Hyprland — developed on Omarchy 4 (the bar widget needs the Omarchy shell; the voice service works on any Hyprland).
- Python 3.11+, PipeWire, PortAudio, `wl-clipboard` + `wtype` (dictation paste), a terminal (Alacritty is preferred: it temporarily replaces Ghostty, which crashes with Claude Code — ghostty#11504), a microphone.
- Codex CLI and/or Claude Code CLI, logged in. Native Claude sessions also need `tmux`.
- Optional: NVIDIA GPU for local `large-v3-turbo` transcription; an OpenAI API key for realtime transcription; a Picoh robot on USB.

Python packages: see `requirements.txt` (openwakeword, faster-whisper, piper-tts, sounddevice, websockets, pyserial…); `install.sh` installs the hash-locked `requirements.lock`. Tested with Python 3.11 and 3.14. To bump a dependency, edit `requirements*.txt` and regenerate: `uv pip compile --universal --generate-hashes --python-version 3.11 --no-header --override requirements-overrides.txt -o requirements.lock requirements.txt` (same for `-gpu`).

---

## Troubleshooting

| Symptom | Check |
|---|---|
| Nothing happens on "hey jarvis" | `jarvis log` — is the service running? `wake_threshold` too high? default mic device (`pactl info`)? |
| It cuts me off mid-sentence | raise `end_silence_seconds` (1.5–2.0) |
| It interrupts itself while speaking | raise `tts_bleed_factor` / `barge_min_rms`; `barge_debug` prints the measured levels in the log |
| The Picoh robot does nothing | `jarvis picoh probe` — no port listed: cable/driver; port listed but no answer: not a Picoh (or `picoh_port` pinned to the wrong one); `[picoh]` lines in `jarvis log`; permission denied: install the udev rule (see [The Picoh robot](#the-picoh-robot)) or re-plug the robot |
| It doesn't stop when I talk over it | lower `barge_min_rms`; check `[barge]` lines in `jarvis log` for your speech level |
| `openai indisponível … fallback local` in the log | key, credits (`credit_balance_exhausted`) or network — answers still come from local whisper |
| Whisper on CPU although I have a GPU | `pip install --require-hashes --no-deps -r requirements-gpu.lock` in the env; `jarvis log` shows `whisper …/cuda` |
| Answers say "I can't access…" / "not authorized" | `system_access` is `off`, you denied (or let time out) the authorization window, or the CLI isn't logged in |
| An "authorization" window pops up | that's `system_access = "ask"` (default): the model wants to run what the window shows — `y` allows, `n` denies. Set `full` to stop being asked (see [Models and machine access](#models-and-machine-access)) |
| Narration is silent, or only says "running a command" | `python ~/.local/bin/jarvis_narrate.py status` shows what `narration = auto` resolved to; `[narr]` lines in `jarvis log` show generation time and failures (Ollama down or model missing → `ollama pull gemma3:4b`; OpenAI `HTTP 429` = no credits). After two failures in a row the backend is off for the rest of the conversation |
| Narration talks too much / too little | `narration_interval_quick` (seconds), or `narration = off` |
| Active bar icons are red | that's the Omarchy theme default; see the note in [The bar widget](#the-bar-widget) |
| Claude answers always say compatibility mode | the native session could not start: check `tmux`, Alacritty and the CLI version; Claude Code also has to trust `~/.local/share/jarvis/workdir` once — run `claude` in that folder and accept the trust question |
| The vocabulary has no effect with Nemotron | the log says the model predates vocabulary support: run `jarvis stt install-nemotron` again |

---

## Security model

What runs where, what `install.sh` writes, which network endpoints are ever
contacted, and how the model's machine access is gated (consent by default,
`full` opt-in) — one page, written for reviewers: [SECURITY.md](../SECURITY.md).

## License

MIT — see `LICENSE`.

### Third-party components

Installed by `install.sh` into the Python environment or `~/.local/share`, each under its own license:

| Component | Role | License |
|---|---|---|
| [openWakeWord](https://github.com/dscripka/openWakeWord) + `hey_jarvis` model | wake word | Apache-2.0 |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) / [CTranslate2](https://github.com/OpenNMT/CTranslate2) | local speech-to-text | MIT |
| Whisper models (OpenAI, via Systran conversions) | STT weights | MIT |
| [Silero VAD](https://github.com/snakers4/silero-vad) (bundled in faster-whisper) | voice activity detection | MIT |
| [Piper](https://github.com/rhasspy/piper) (`piper-tts`) | text-to-speech, called as a subprocess | GPL-3.0-or-later |
| Piper voices `pt_BR-faber-medium`, `en_US-lessac-medium` | TTS voices | see each voice's `MODEL_CARD` on Hugging Face (`rhasspy/piper-voices`) |
| [sounddevice](https://github.com/spatialaudio/python-sounddevice) / PortAudio | microphone | MIT / MIT |
| [onnxruntime](https://github.com/microsoft/onnxruntime) | ONNX inference | MIT |
| [websockets](https://github.com/python-websockets/websockets) | OpenAI Realtime client | BSD-3-Clause |
| NumPy | audio buffers | BSD-3-Clause |
| NVIDIA cuBLAS / cuDNN wheels (optional, `requirements-gpu.txt`) | CUDA for local Whisper | NVIDIA EULA |

Codex CLI and Claude Code CLI are not bundled — you install and log into them yourself, under their own terms. Using the OpenAI Realtime API or the model CLIs sends your speech/questions to those providers.
