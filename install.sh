#!/bin/bash
# Jarvis installer — idempotent. Run from the plugin/repo folder:
#   bash install.sh              # full install (python env, models, voices, scripts, systemd service)
#   bash install.sh --update     # same, minus system packages: re-applies the lock, re-verifies
#                                # models/voices, re-copies scripts, restarts the service (after git pull)
#   bash install.sh --uninstall  # stop/disable the service, stop model scopes, remove scripts,
#                                # unit and ~/.local/share/jarvis (venv, models, workdir)
#                                # (keeps ~/.config/jarvis and the Piper voices; add --purge to remove them)
#
# Python environment: a dedicated venv at ~/.local/share/jarvis/venv, always.
# Packages come from requirements.lock (complete transitive set, sha256 per
# artifact, installed with --require-hashes --no-deps). GPU wheels (cuBLAS/cuDNN,
# requirements-gpu.lock) are installed when an NVIDIA GPU is detected.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="$HOME/.local/bin"
SHARE="$HOME/.local/share/jarvis"
VENV="$SHARE/venv"
VOICES="$HOME/.local/share/piper-voices"
UNIT_DIR="$HOME/.config/systemd/user"
RUNTIME="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
UPDATE_ONLY=0
STAGE=""
for argument in "$@"; do
  case "$argument" in
    --update) UPDATE_ONLY=1 ;;
    --uninstall|--purge|--picoh-udev) ;;
    --stage) [[ $# == 2 && $1 == --stage && -n $2 && $2 != -* ]] || { echo 'Usage: install.sh --stage DIRECTORY' >&2; exit 2; }; STAGE=$2; break ;;
    *) echo "Unknown installer argument: $argument" >&2; exit 2 ;;
  esac
done
if [[ " $* " == *" --purge "* && ${1:-} != --uninstall ]]; then
  echo '--purge requires --uninstall' >&2; exit 2
fi

say() { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33mwarning:\033[0m %s\n' "$*"; }
need() { command -v "$1" >/dev/null 2>&1; }

# fetch_verified <url> <sha256> <dest> <max_bytes>: downloads only when the file
# is missing or its hash does not match; a mismatch after download aborts the
# install. The download itself is capped at <max_bytes>: curl refuses a larger
# announced size, and `head -c` cuts the stream (curl dies on the closed pipe)
# when the size is not announced — a remote endpoint cannot write more than the
# ceiling to disk, whatever it sends for however long.
fetch_verified() {
  local url="$1" sha="$2" dest="$3" max="$4" size
  if [[ -f "$dest" ]] && echo "$sha  $dest" | sha256sum -c --quiet - 2>/dev/null; then
    return 0
  fi
  [[ -f "$dest" ]] && warn "$(basename "$dest") exists with a different checksum — re-downloading"
  curl -sSL --fail --proto '=https' --tlsv1.2 --max-time 600 --max-filesize "$max" "$url" \
    | head -c "$((max + 1))" > "$dest.tmp" || true
  size=$(stat -c %s "$dest.tmp" 2>/dev/null || echo 0)
  if (( size > max )); then
    rm -f "$dest.tmp"
    warn "$(basename "$dest") is larger than its $((max / 1024 / 1024)) MiB ceiling — not installed"
    exit 1
  fi
  echo "$sha  $dest.tmp" | sha256sum -c --quiet - || {
    rm -f "$dest.tmp"
    warn "checksum mismatch for $(basename "$dest") — not installed"
    exit 1
  }
  mv "$dest.tmp" "$dest"
}
VOICE_MAX_BYTES=$((128 * 1024 * 1024))   # a Piper medium voice is ~63 MB
OWW_MAX_BYTES=$((32 * 1024 * 1024))      # openWakeWord models are 1–4 MB

SCRIPTS=(voice-launcher voice-launcher.py jarvis jarvis_config.py jarvis-config.py jarvis_i18n.py
         jarvis_stt.py jarvis_nemotron.py jarvis_events.py jarvis_dictate.py jarvis_dictation_stream.py jarvis_narrate.py jarvis-window.py jarvis-conversation.py jarvis-app.py jarvis-panel.py
         jarvis_consent.py jarvis-consent.py jarvis_consent_mcp.py jarvis_consent_bridge.py jarvis_picoh.py dev-layout
         jarvis_routing.py jarvis_router_api.py jarvis_router_jev.py jarvis_router_local.py
         jarvis_http.py jarvis_sessions.py jarvis_agent_policy.py jarvis_agent_codex.py
         jarvis_agent_claude.py jarvis_agent_opencode.py jarvis_opencode_config.py
         jarvis_conversation_routing.py jarvis-router.py)

install_runtime_files() {
  local destination_bin="$1" destination_share="$2" file
  mkdir -p "$destination_bin" "$destination_share"
  for file in "${SCRIPTS[@]}"; do
    install -Dm755 "$HERE/bin/$file" "$destination_bin/$file"
  done
  mkdir -p "$destination_share/app" "$destination_share/plugins"
  cp -rL "$HERE/app/." "$destination_share/app/"
  rm -rf "$destination_share/plugins/jarvis-consent"
  cp -rL "$HERE/plugins/jarvis-consent" "$destination_share/plugins/jarvis-consent"
  install -Dm755 "$HERE/scripts/install-router-local.sh" "$destination_share/router-tools/scripts/install-router-local.sh"
  for file in requirements-router-local.txt requirements-router-local.lock; do
    install -Dm644 "$HERE/$file" "$destination_share/router-tools/$file"
  done
}

if [[ -n $STAGE ]]; then
  install_runtime_files "$STAGE/bin" "$STAGE/share/jarvis"
  say "Runtime staged in $STAGE; no environments, downloads or services changed"
  exit 0
fi

if [[ ${1:-} == "--uninstall" ]]; then
  say "Stopping and disabling voice-launcher.service"
  systemctl --user disable --now voice-launcher.service 2>/dev/null || true
  systemctl --user stop jarvis-resume.timer 2>/dev/null || true
  session_python="$SHARE/venv/bin/python"
  [[ -x $session_python ]] || session_python=python3
  if [[ -f $BIN_DIR/jarvis_sessions.py ]]; then
    for record in "$SHARE"/sessions/*/session.json; do
      [[ -f $record ]] || continue
      identifier=$(basename "$(dirname "$record")")
      [[ $identifier =~ ^[a-f0-9]{32}$ ]] || continue
      "$session_python" "$BIN_DIR/jarvis_sessions.py" stop "$identifier" 2>/dev/null || true
      systemctl --user stop "jarvis-watch-$identifier.service" "jarvis-session-$identifier.scope" 2>/dev/null || true
    done
  fi
  # model calls run in their own scopes (they survive a service restart on purpose)
  systemctl --user list-units --plain --no-legend 'jarvis-model-*' 2>/dev/null | awk '{print $1}' \
    | xargs -r systemctl --user stop 2>/dev/null || true
  rm -f "$UNIT_DIR/voice-launcher.service"; systemctl --user daemon-reload
  say "Removing scripts from $BIN_DIR"
  for f in "${SCRIPTS[@]}"; do rm -f "$BIN_DIR/$f"; done
  rm -f "$HOME/.local/share/applications/jarvis.desktop"
  say "Removing $SHARE (venv, models, panel app, workdir)"
  rm -rf "$SHARE"
  rm -rf "$RUNTIME/jarvis-consent" "$RUNTIME/jarvis-model"
  rm -f "$RUNTIME"/jarvis-state.json "$RUNTIME"/jarvis-state.tmp "$RUNTIME"/jarvis-quit \
        "$RUNTIME"/jarvis-tts.json "$RUNTIME"/jarvis-tts.tmp \
        "$RUNTIME"/jarvis-wake-off "$RUNTIME"/jarvis-dictating "$RUNTIME"/jarvis-dictate.cmd \
        "$RUNTIME"/jarvis-talk "$RUNTIME"/jarvis-polishing "$RUNTIME"/jarvis-skip-polish \
        "$RUNTIME"/jarvis-meeting-paused "$RUNTIME"/jarvis-resume-at
  rm -f "$RUNTIME/jarvis-active-session.json" "$RUNTIME"/jarvis-claude-*.sock
  if [[ -f /etc/udev/rules.d/60-jarvis-picoh.rules ]]; then
    # root-owned: never removed silently, the same way it was never installed silently
    say "The Picoh udev rule stays. Remove it with: sudo rm /etc/udev/rules.d/60-jarvis-picoh.rules && sudo udevadm control --reload-rules"
  fi
  if [[ ${2:-} == "--purge" ]]; then
    say "Removing ~/.config/jarvis and Piper voices"
    rm -rf "$HOME/.config/jarvis" "$VOICES"
  else
    say "Kept ~/.config/jarvis (settings, profiles) and $VOICES — pass --purge to remove them"
  fi
  say "Uninstalled. Remove the bar widget with: omarchy plugin remove atzingen.jarvis"
  exit 0
fi

# --- 1. system dependencies ---------------------------------------------------
if (( ! UPDATE_ONLY )); then
  say "Checking system dependencies"
  missing=()
  need python3 || missing+=(python)
  need alacritty || missing+=(alacritty)   # conversation, authorization and settings windows
  need pactl || missing+=(pipewire-pulse)
  need wl-copy || missing+=(wl-clipboard)
  need wtype || missing+=(wtype)
  ldconfig -p 2>/dev/null | grep -q libportaudio || missing+=(portaudio)
  if (( ${#missing[@]} )); then
    if need omarchy; then
      say "Installing: ${missing[*]} (via omarchy pkg add)"
      omarchy pkg add "${missing[@]}"
    else
      warn "install these packages and re-run: ${missing[*]}"
      exit 1
    fi
  fi
  need codex || warn "Codex CLI not found — fast questions need it (or set quick_provider = \"claude\")."
  need claude || warn "Claude Code CLI not found — optional alternative subscription agent."
fi

# --- 2. python environment ------------------------------------------------------
# Always the plugin's own venv: nothing pre-installed elsewhere becomes service code.
if [[ ! -x "$VENV/bin/python" ]]; then
  say "Creating venv at $VENV"
  python3 -m venv "$VENV"
fi
PY="$VENV/bin/python"
{
  # requirements*.lock are the complete transitive set, every artifact pinned to
  # its sha256 (generated from requirements*.txt with `uv pip compile
  # --generate-hashes`). --require-hashes refuses anything not in the lock and
  # --no-deps disables the resolver, so the index cannot substitute a package
  # after review. pip itself is not upgraded: the interpreter's bundled pip is used.
  say "Installing Python packages (hash-locked)"
  "$PY" -m pip install -q --require-hashes --no-deps -r "$HERE/requirements.lock"
  if need nvidia-smi && nvidia-smi >/dev/null 2>&1; then
    say "NVIDIA GPU detected — installing CUDA libraries for local Whisper (hash-locked)"
    "$PY" -m pip install -q --require-hashes --no-deps -r "$HERE/requirements-gpu.lock"
  fi
}

# --- 3. voices ------------------------------------------------------------------
{
  say "Piper voices (pt-BR + en-US) in $VOICES"
  mkdir -p "$VOICES"
  # Pinned to an immutable revision of rhasspy/piper-voices, and every file is
  # verified against its sha256 — also when it already exists (a stale or
  # tampered file is re-downloaded, never used).
  PIPER_REV="39ab474be869e9181350af6a65e4953eef67aaa0"
  base="https://huggingface.co/rhasspy/piper-voices/resolve/$PIPER_REV"
  voice_files=(
    "pt/pt_BR/faber/medium/pt_BR-faber-medium.onnx 858555e3a064209c57088fe6bd70c4c3dc54d03eaa00c45d5ecaf43a33f95aa7"
    "pt/pt_BR/faber/medium/pt_BR-faber-medium.onnx.json 7e694de195ae3fc36dd732c445eb04fb49b649854893cb5506b978f0d50a1d6f"
    "en/en_US/lessac/medium/en_US-lessac-medium.onnx 5efe09e69902187827af646e1a6e9d269dee769f9877d17b16b1b46eeaaf019f"
    "en/en_US/lessac/medium/en_US-lessac-medium.onnx.json efe19c417bed055f2d69908248c6ba650fa135bc868b0e6abb3da181dab690a0"
  )
  for entry in "${voice_files[@]}"; do
    read -r spec sha <<<"$entry"
    fetch_verified "$base/$spec" "$sha" "$VOICES/${spec##*/}" "$VOICE_MAX_BYTES"
  done

  # openWakeWord 0.6 ships no model files: the wake-word and feature models
  # come from a fixed GitHub release of dscripka/openWakeWord and are verified
  # against their sha256 before being placed where the package looks for them
  # (its own resources/models directory inside the env). Only the ONNX files:
  # Jarvis loads them with onnxruntime. The package's own download_models()
  # helper (unpinned, no checksum) is never called.
  OWW_DIR="$("$PY" -c 'import openwakeword, os; print(os.path.join(os.path.dirname(openwakeword.__file__), "resources", "models"))')"
  say "openWakeWord models in $OWW_DIR"
  mkdir -p "$OWW_DIR"
  oww_base="https://github.com/dscripka/openWakeWord/releases/download/v0.5.1"
  oww_files=(
    "melspectrogram.onnx ba2b0e0f8b7b875369a2c89cb13360ff53bac436f2895cced9f479fa65eb176f"
    "embedding_model.onnx 70d164290c1d095d1d4ee149bc5e00543250a7316b59f31d056cff7bd3075c1f"
    "hey_jarvis_v0.1.onnx 94a13cfe60075b132f6a472e7e462e8123ee70861bc3fb58434a73712ee0d2cb"
    "alexa_v0.1.onnx 6ff566a01d12670e8d9e3c59da32651db1575d17272a601b7f8a39283dfbae3e"
    "hey_mycroft_v0.1.onnx c2a311e8fa1338de89c31b3b46dc4dffd4af2f9a8d6ddead48893c2d301b1f18"
    "hey_rhasspy_v0.1.onnx 5a9b3ed3be2910e35780e097905aa9f35a9c10038df47914cf2b3ec4d670f6ea"
  )
  for entry in "${oww_files[@]}"; do
    read -r name sha <<<"$entry"
    fetch_verified "$oww_base/$name" "$sha" "$OWW_DIR/$name" "$OWW_MAX_BYTES"
  done
}

# --- 4. scripts -----------------------------------------------------------------
say "Installing scripts to $BIN_DIR"
install_runtime_files "$BIN_DIR" "$SHARE"
case ":$PATH:" in *":$BIN_DIR:"*) ;; *) warn "$BIN_DIR is not on your PATH — the bar widget and keybindings need it." ;; esac

# --- 4b. Picoh robot (optional) -------------------------------------------------
# Serial access without root: the udev rule tags Pico (2e8a) and CH340 (1a86)
# serial devices for the logged-in user. The only root-owned file this project
# can touch, so it is never written silently: only after an explicit "y" here
# (or `--picoh-udev`); otherwise the command is printed for the user to run.
RULE="/etc/udev/rules.d/60-jarvis-picoh.rules"
RULE_CMD="sudo install -Dm644 $HERE/integrations/60-jarvis-picoh.rules $RULE && sudo udevadm control --reload-rules && sudo udevadm trigger --subsystem-match=tty"
if ! cmp -s "$HERE/integrations/60-jarvis-picoh.rules" "$RULE" 2>/dev/null; then
  install_rule=no
  if [[ " $* " == *" --picoh-udev "* ]]; then
    install_rule=yes
  elif [[ -t 0 ]]; then
    printf '\033[1;36m==>\033[0m Picoh robot (optional): install the udev rule for serial access without root? [y/N] '
    read -r answer && [[ $answer == [yY] ]] && install_rule=yes
  fi
  if [[ $install_rule == yes ]]; then
    say "Installing the udev rule for the Picoh robot ($RULE)"
    sudo install -Dm644 "$HERE/integrations/60-jarvis-picoh.rules" "$RULE"
    sudo udevadm control --reload-rules && sudo udevadm trigger --subsystem-match=tty || true
  else
    warn "Picoh robot (optional): skipped the udev rule. If you have a Picoh, run: $RULE_CMD"
  fi
fi

# --- 5. systemd user service ---------------------------------------------------
say "Installing voice-launcher.service"
install -Dm644 "$HERE/systemd/voice-launcher.service" "$UNIT_DIR/voice-launcher.service"

# the model's working directory in `ask` mode: recreated empty at every install
rm -rf "$SHARE/workdir"; mkdir -p "$SHARE/workdir"

say "Installing desktop entry (Jarvis in the app launcher)"
mkdir -p "$HOME/.local/share/applications"
sed "s|@BIN@|$BIN_DIR|" "$HERE/integrations/jarvis.desktop" | grep -v '^#' \
  > "$HOME/.local/share/applications/jarvis.desktop"
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$HOME/.local/share/applications" || true
systemctl --user daemon-reload
systemctl --user enable voice-launcher.service >/dev/null 2>&1 || true
if systemctl --user is-active --quiet voice-launcher.service; then
  systemctl --user restart voice-launcher.service
else
  systemctl --user start voice-launcher.service
fi
sleep 2
if systemctl --user is-active --quiet voice-launcher.service; then
  say "Jarvis is running. Say \"hey jarvis\"."
else
  warn "service failed to start — check: journalctl --user -u voice-launcher -n 50"
fi

# --- 6. keybindings hint --------------------------------------------------------
if [[ -f "$HOME/.config/hypr/bindings.lua" ]] && ! grep -q "jarvis" "$HOME/.config/hypr/bindings.lua"; then
  cat <<EOF

Optional Hyprland keybindings (toggle, push-to-talk, dictation with Ctrl+Shift+K/L):
  see integrations/hypr-bindings.lua — append it to ~/.config/hypr/bindings.lua
EOF
fi
say "Settings: jarvis config   |   Logs: jarvis log"
