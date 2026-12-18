#!/usr/bin/env python
"""
voice-launcher: 'ehi er0s' + fala -> o modelo decide -> ação/resposta.

Não há palavras-chave: tudo que você diz vai pro modelo, que entende a
intenção e responde falando e/ou acionando marcadores que o launcher executa
(ver ACTION_PROTOCOL): <<ABRIR_PROJETO: x>>, <<ABRIR_APP: x>>, <<DORMIR>>,
<<FIM>>. Pedidos livres sobre a máquina ele executa sozinho (system_access).
Exceções mínimas, locais: "fim"/"pausa" como palavra solta. O roteamento é
opcional; por padrão, toda pergunta segue para o agente por assinatura.

A captura de fala é por VAD (silero, embutido no faster-whisper): grava
enquanto você fala e encerra após END_SILENCE_SECONDS de silêncio contínuo,
sem tempo fixo. Depois de cada resposta abre uma janela de
FOLLOWUP_SECONDS pra emendar a próxima fala sem repetir a wake word;
o contexto das trocas anteriores vai junto pro modelo.

Durante a fase busy (pensando/falando a resposta), falar por cima interrompe
o Er0s e a fala é capturada e encadeada na conversa (barge-in, com gate de
energia pra ele não se auto-interromper ouvindo a própria voz na caixa).

Uma janela persistente (alacritty float + jarvis-window.py) abre no wake e
acompanha a conversa inteira: fase atual com countdown, últimas trocas e
dicas de voz/tecla no rodapé. Tecla q/Esc na janela encerra a conversa.
Trabalho que estoura o prazo (HANDOFF_SECONDS_*) não é morto: é entregue a
um terminal rascunho separado, onde segue executando até terminar.
"""

import argparse
import json
import os
import queue
import signal
import difflib
import re
import shlex
import shutil
import subprocess
import tempfile
import threading
import time
import wave
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import sounddevice as sd
from faster_whisper.vad import get_vad_model
from openwakeword.model import Model as WakeModel

import jarvis_config  # mesmo diretório (~/.local/bin)
import jarvis_consent
import jarvis_dictate
import jarvis_events
import jarvis_narrate
import jarvis_picoh
import jarvis_i18n
import jarvis_stt
import jarvis_routing
import jarvis_conversation_routing
import jarvis_agent_policy
from jarvis_i18n import T

# Tudo que é ajustável vem de ~/.config/jarvis/config.toml (UI: `hey-er0s config`);
# os defaults e a descrição de cada chave estão em jarvis_config.SETTINGS.
CFG = jarvis_config.load()


def _hits(spec: str) -> tuple[int, int]:
    need, window = spec.split("/")
    return int(need), int(window)


SAMPLE_RATE = 16000
CHUNK = 1280  # 80ms @ 16kHz (openWakeWord default)
LANG = jarvis_i18n.norm_lang(CFG["language"])
jarvis_i18n.set_address(CFG.get("address", ""))   # "senhor"/"sir" ou o tratamento escolhido
DEV_DIR = Path(CFG["dev_dir"]).expanduser()
VOICE_NAME = CFG["voice"] if CFG["voice"] != "auto" else jarvis_i18n.DEFAULT_VOICE[LANG]
KOKORO = VOICE_NAME.startswith("kokoro:")
KOKORO_VOICE = VOICE_NAME.split(":", 1)[1] if KOKORO else ""
VOICE = jarvis_config.VOICES_DIR / (f"{KOKORO_VOICE}.onnx" if KOKORO else f"{VOICE_NAME}.onnx")
VOICE_LENGTH_SCALE = CFG["voice_length_scale"]
LAYOUT_SCRIPT = Path(CFG["layout_script"]).expanduser()
WAKE_WORD = CFG["wake_word"]
WAKE_THRESHOLD = CFG["wake_threshold"]
GREETING = CFG["greeting"] or T(LANG, "greeting")

# Captura por VAD: fim de fala = silêncio contínuo, não tempo fixo.
VAD_FRAME = 2560              # 160ms @ 16kHz — múltiplo de 512 exigido pelo silero
VAD_SPEECH_THRESHOLD = CFG["vad_speech_threshold"]
END_SILENCE_SECONDS = CFG["end_silence_seconds"]
MAX_UTTERANCE_SECONDS = CFG["max_utterance_seconds"]
FIRST_SPEECH_WAIT_SECONDS = CFG["first_speech_wait_seconds"]
PREROLL_CHUNKS = CFG["preroll_chunks"]

# Conversa encadeada: após cada resposta, janela pra follow-up sem wake word.
FOLLOWUP_SECONDS = CFG["followup_seconds"]
MAX_HISTORY_EXCHANGES = CFG["max_history_exchanges"]

# Barge-in: fala do usuário durante a fase busy interrompe e encadeia.
# Medido em 2026-08-28 (QuadCast + caixas): ambiente rms≈0.0045, vazamento do
# TTS no mic rms≈0.0066 (pico 0.011) — o mic quase não ouve as caixas.
BARGE_MIN_RMS = CFG["barge_min_rms"]
TTS_BLEED_FACTOR = CFG["tts_bleed_factor"]
BARGE_TTS_WARMUP_FRAMES = CFG["barge_tts_warmup_frames"]
BARGE_HITS_TTS = _hits(CFG["barge_hits_tts"])
BARGE_HITS_IDLE = _hits(CFG["barge_hits_idle"])
BARGE_DEBUG = CFG["barge_debug"]

# Janela persistente da conversa (alacritty float rodando jarvis-window.py).
WINDOW_ENABLED = CFG["window_enabled"]
PICOH_ENABLED = CFG["picoh"] != "off"   # robô Picoh como rosto (daemon jarvis_picoh.py)
PICOH_PORT = CFG["picoh_port"]
_RUNTIME_DIR = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
STATE_FILE = _RUNTIME_DIR / "jarvis-state.json"
QUIT_FLAG = _RUNTIME_DIR / "jarvis-quit"
WAKE_OFF_FILE = _RUNTIME_DIR / "jarvis-wake-off"  # existe = sem escuta da wake word (só atalhos)
TALK_REQUEST_FILE = _RUNTIME_DIR / "jarvis-talk"
VIEWER_SCRIPT = Path(__file__).resolve().parent / "jarvis-window.py"

# Acesso do modelo à máquina: "ask" (default) roda o CLI sem bypass e cada ação
# que altera algo passa por jarvis_consent (janela com o comando exato);
# "full" = --dangerously-* como antes; "off" = sem tools / sandbox só leitura.
SYSTEM_ACCESS = CFG["system_access"]
CONSENT_TIMEOUT = jarvis_consent.DEFAULT_TIMEOUT  # s até negar sozinho
CONSENT_MCP = Path(__file__).resolve().parent / "jarvis_consent_mcp.py"
# cwd do CLI em "ask": pasta vazia própria do plugin (o modelo não tem tool de
# leitura; tudo passa pela tool `run` do servidor MCP, com autorização).
ASK_WORKDIR = jarvis_consent.WORKDIR
# arquivos de trabalho de cada chamada ao modelo (resposta, eventos, stderr,
# pergunta): só no runtime dir do usuário (0700), nunca em /tmp compartilhado
MODEL_TMP_DIR = _RUNTIME_DIR / "jarvis-model"
# Transcrições, respostas e texto ditado só vão pro log (journal) se o usuário
# pedir; por padrão o log traz tamanhos e tempos.
LOG_TEXT = bool(CFG.get("log_transcripts", False))

# Prazo até entregar trabalho lento a um terminal rascunho (segue rodando lá),
# e vida total de um trabalho entregue: depois disso o scope inteiro é parado.
HANDOFF_SECONDS_QUICK = CFG["handoff_seconds_quick"]
HANDOFF_SECONDS_DEEP = CFG["handoff_seconds_deep"]
HANDOFF_MAX_SECONDS = int(CFG.get("handoff_max_minutes", 30)) * 60

# Tetos da saída do modelo. O CLI (e o que ele executa) é um produtor não
# confiável: stdout e stderr chegam por pipe e o launcher grava nos arquivos só
# até o teto — passou, o pipe fecha (o produtor leva EPIPE) e o scope inteiro
# cai; o arquivo da resposta (escrito pelo CLI) é vigiado a cada 0,2 s, também
# durante o handoff.
MODEL_MAX_EVENTS_BYTES = 32 * 1024 * 1024   # stdout: eventos JSONL
MODEL_MAX_STDERR_BYTES = 4 * 1024 * 1024    # stderr
MODEL_MAX_ANSWER_BYTES = 1 * 1024 * 1024    # arquivo da resposta final
MODEL_MAX_LINE_BYTES = 1 * 1024 * 1024      # uma linha JSONL (nunca lida inteira acima disso)

# Narração de progresso: a cada N s sem fala, uma frase curta do que o modelo
# está fazendo (jarvis_narrate). "auto" é resolvido no início de cada conversa.
NARRATION_MODE = CFG["narration"]
NARRATION_INTERVAL_QUICK = CFG["narration_interval_quick"]
NARRATION_INTERVAL_DEEP = CFG["narration_interval_deep"]

# Prompt de sistema compartilhado pelos dois provedores (vazio = padrão do idioma).
CLAUDE_SYSTEM = jarvis_i18n.system_prompt(LANG, CFG["system_prompt"])

# Perguntas rápidas (não-deep): "codex" (Codex CLI) ou "claude" (Claude Code CLI).
QUICK_PROVIDER = CFG["quick_provider"]

# Executor pra rodar ask_model em paralelo com o ack falado.
# Single worker: no máximo uma pergunta em voo por vez.
claude_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="claude")

# Interrupção por hotword: durante TTS/espera do modelo, se "ehi er0s"
# dispara de novo, cancelamos o que está rolando. Threshold elevado em relação
# ao wake normal pra reduzir falso-positivo do próprio TTS vazando pro mic.
INTERRUPT_THRESHOLD_BOOST = CFG["interrupt_threshold_boost"]

# --- utils -----------------------------------------------------------

def _txt(text: str, n: int = 200) -> str:
    """Texto pro log: o conteúdo só com log_transcripts = true; senão o tamanho."""
    text = str(text)
    return repr(text[:n]) if LOG_TEXT else f"<{len(text)} chars>"


def private_tmp(prefix: str, suffix: str) -> Path:
    """Arquivo temporário 0600 em $XDG_RUNTIME_DIR/jarvis-model (dir 0700)."""
    MODEL_TMP_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=prefix, suffix=suffix, dir=str(MODEL_TMP_DIR))
    os.close(fd)
    return Path(name)


def sweep_model_tmp(max_age: float = 24 * 3600) -> None:
    """Remove restos de chamadas antigas (handoffs que ninguém fechou)."""
    if not MODEL_TMP_DIR.is_dir():
        return
    now = time.time()
    for p in MODEL_TMP_DIR.iterdir():
        try:
            if now - p.stat().st_mtime > max_age:
                p.unlink()
        except OSError:
            pass


def list_projects() -> list[str]:
    """Subpastas reais de dev_dir (sem symlinks: um link pra fora da pasta não
    vira "projeto" que o dev-layout abre)."""
    if not DEV_DIR.is_dir():
        return []
    return sorted(p.name for p in DEV_DIR.iterdir()
                  if p.is_dir() and not p.is_symlink() and not p.name.startswith("."))


def _norm(s: str) -> str:
    return "".join(c for c in s.lower() if c.isalnum())


def match_project(text: str) -> str | None:
    projs = list_projects()
    text_n = _norm(text)
    if not text_n:
        return None
    # 1) substring (ambos sentidos)
    for p in projs:
        pn = _norm(p)
        if pn and (pn in text_n or text_n in pn):
            return p
    # 2) fuzzy
    norms = [_norm(p) for p in projs]
    m = difflib.get_close_matches(text_n, norms, n=1, cutoff=0.55)
    if m:
        return projs[norms.index(m[0])]
    return None


APP_DIRS = ("/usr/share/applications", "~/.local/share/applications")


def launch_detached(cmd: list[str], env: dict | None = None) -> None:
    """Lança processo fora do cgroup do serviço (sobrevive a restart do Er0s).

    uwsm-app coloca o app num scope próprio em app-graphical.slice, como o
    launcher do Omarchy faz; fallback systemd-run --scope. O umask volta ao
    padrão (o serviço roda com UMask=0077, que não deve vazar pros apps).
    """
    if shutil.which("uwsm-app"):
        full = ["uwsm-app", "--"] + cmd
    elif shutil.which("systemd-run"):
        full = ["systemd-run", "--user", "--scope", "--quiet", "--collect", "--"] + cmd
    else:
        full = cmd
    subprocess.Popen(full, start_new_session=True, env=env,
                     preexec_fn=lambda: os.umask(0o022),
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def scoped(cmd: list[str], unit: str | None = None) -> list[str]:
    """Prefixo pra rodar `cmd` num scope transiente próprio (fora do cgroup do
    serviço) mantendo o pid real como filho direto — systemd-run --scope faz
    exec no comando, então proc.pid/kill continuam válidos. Com `unit`, o scope
    tem nome fixo e `stop_scope(unit)` mata tudo que ele contém."""
    if shutil.which("systemd-run"):
        extra = [f"--unit={unit}"] if unit else []
        return ["systemd-run", "--user", "--scope", "--quiet", "--collect", *extra, "--"] + cmd
    return cmd


def pump(src, path: Path, limit: int, on_overflow, name: str = "saída") -> int:
    """Copia um pipe do CLI (stdout ou stderr) para `path` até `limit` bytes.
    Ao passar do teto fecha o pipe — o produtor leva EPIPE/SIGPIPE na próxima
    escrita — e chama `on_overflow(motivo)`, que derruba o scope. Devolve os
    bytes gravados. (RLIMIT_FSIZE não serve aqui: valeria também para os
    bancos SQLite do próprio Codex, que passam de 256 MiB, e o mataria na hora.)"""
    written = 0
    try:
        with open(path, "wb") as out:
            while True:
                chunk = src.read1(65536) if hasattr(src, "read1") else src.read(65536)
                if not chunk:
                    break
                if written + len(chunk) > limit:
                    out.write(chunk[: max(0, limit - written)])
                    out.flush()
                    written = limit + 1
                    on_overflow(f"{name} passou de {limit // (1024 * 1024)} MiB")
                    break
                out.write(chunk)
                out.flush()
                written += len(chunk)
    except OSError:
        pass
    finally:
        try:
            src.close()
        except OSError:
            pass
    return written


def read_bounded(path: Path, limit: int) -> tuple[str, bool]:
    """Lê no máximo `limit` bytes de um arquivo escrito pelo modelo. Devolve
    (texto, estourou): nunca carrega em memória mais que o teto."""
    try:
        with open(path, "rb") as f:
            data = f.read(limit + 1)
    except OSError:
        return "", False
    if len(data) > limit:
        return data[:limit].decode(errors="replace"), True
    return data.decode(errors="replace"), False


def output_overflow(files: dict[str, tuple[Path, int]]) -> str | None:
    """Motivo do estouro se algum arquivo de saída do modelo passou do seu teto."""
    for name, (path, limit) in files.items():
        try:
            size = path.stat().st_size
        except OSError:
            continue
        if size > limit:
            return f"{name} passou de {limit // (1024 * 1024)} MiB ({size} bytes)"
    return None


def stop_scope(unit: str | None, proc: subprocess.Popen) -> None:
    """Cancela um trabalho do modelo inteiro: o CLI, o que ele lançou (bash, o
    servidor de consentimento), qualquer autorização pendente e o grant
    "permitir o resto desta pergunta"."""
    jarvis_consent.cancel_all()
    jarvis_consent.revoke_grants(unit)
    finish_scope(unit)
    if proc.poll() is None:
        proc.kill()
    proc.wait()


def finish_scope(unit: str | None) -> None:
    """Encerra o scope de uma chamada já respondida: nada que o modelo deixou
    rodando (um comando autorizado em background) sobrevive à resposta."""
    if unit and shutil.which("systemctl"):
        subprocess.run(["systemctl", "--user", "stop", f"{unit}.scope"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)


def tui_launch_cmd(cmd: list[str]) -> list[str]:
    """Comando pra abrir um app de terminal como o Omarchy faz (Super+Ctrl+T):
    omarchy-launch-tui -> janela flutuante com app-id org.omarchy.<app>."""
    if shutil.which("omarchy-launch-tui"):
        return ["omarchy-launch-tui"] + cmd
    return ["alacritty", "-e"] + cmd


def match_application(query: str) -> tuple[str, list[str], bool] | None:
    """Procura aplicativo instalado (desktop entries; fallback: PATH).

    Retorna (nome_falado, comando, terminal) ou None.
    """
    q = _norm(query)
    if not q:
        return None

    entries: list[tuple[str, str, str, bool]] = []  # (stem, name, exec, terminal)
    for d in APP_DIRS:
        for f in Path(d).expanduser().glob("*.desktop"):
            try:
                txt = f.read_text(errors="ignore")
            except OSError:
                continue
            if "NoDisplay=true" in txt:
                continue
            name = exec_ = None
            terminal = False
            is_app = False
            for line in txt.splitlines():
                if line.startswith("Name=") and name is None:
                    name = line[5:].strip()
                elif line.startswith("Exec=") and exec_ is None:
                    exec_ = line[5:].strip()
                elif line.startswith("Terminal=") and "true" in line.lower():
                    terminal = True
                elif line.strip() == "Type=Application":
                    is_app = True
            if exec_ and is_app:
                entries.append((f.stem, name or f.stem, exec_, terminal))

    best = None
    # 1) igual, ou a fala contida no nome ("chrome" -> "google chrome")
    for entry in entries:
        for key in (_norm(entry[0]), _norm(entry[1])):
            if key and (key == q or q in key):
                best = entry
                break
        if best:
            break
    # 2) nome contido na fala — só nomes com tamanho razoável (evita "R" ⊂ "chrome")
    if best is None:
        for entry in entries:
            for key in (_norm(entry[0]), _norm(entry[1])):
                if len(key) >= 4 and key in q:
                    best = entry
                    break
            if best:
                break
    if best is None:
        keyed = []
        for entry in entries:
            keyed.append((_norm(entry[0]), entry))
            keyed.append((_norm(entry[1]), entry))
        m = difflib.get_close_matches(q, [k for k, _ in keyed], n=1, cutoff=0.7)
        if m:
            best = next(e for k, e in keyed if k == m[0])

    if best:
        _stem, name, exec_, terminal = best
        cmd = shlex.split(re.sub(r"%[a-zA-Z]", "", exec_).strip())
        return (name, cmd, terminal)
    # sem fallback pro PATH: a allowlist são as desktop entries instaladas
    return None


def parse_command(text: str):
    """
    Roteamento mínimo do texto transcrito. Quem entende a intenção é o modelo
    (ver ACTION_PROTOCOL); aqui só ficam os comandos locais de uma palavra.

    Retorna (kind, payload):
        ("ask",   ("<fala>", deep: bool))
        ("end",   None)   palavra solta: fim / encerrar / chega
        ("hush",  None)   palavra solta: pausa / pare / quieto
        ("noop",  None)   transcrição vazia
    """
    if not text or not text.strip():
        return ("noop", None)

    t_norm = _norm(text)

    if t_norm in ("fim", "encerrar", "encerra", "chega", "fimdaconversa"):
        return ("end", None)
    if t_norm in ("pausa", "pause", "para", "pare", "quieto", "silencio", "calado"):
        return ("hush", None)

    return ("ask", (text, False))


# --- protocolo de ações (o modelo decide, o launcher executa) ---------------

# Um marcador é uma linha inteira, e só conta nas linhas FINAIS da resposta
# (o protocolo pede assim). Um marcador citado no meio do texto — conteúdo de um
# arquivo que o modelo leu, por exemplo — não executa nada.
ACTION_LINE_RE = re.compile(r"^\s*<<\s*(FIM|DORMIR|ABRIR_PROJETO|ABRIR_APP)\s*(?::\s*(.*?))?\s*>>\s*$")
# palavras que precisam estar na FALA do usuário pra <<DORMIR>> valer
SUSPEND_WORDS_RE = re.compile(r"\b(dormir|durma|suspend\w*|hibern\w*|sleep|descans\w*)\b", re.I)


def action_protocol(access: str, provider: str) -> str:
    """Trecho anexado ao prompt de sistema: as ações que o launcher executa, o
    resumo do ambiente (quando o modelo pode agir na máquina) e como funciona a
    autorização no modo `ask` — que difere por provedor: o Claude Code pede
    permissão por tool (servidor MCP); o Codex fica em sandbox e propõe
    comandos pela tool `run` do servidor MCP, que pede consentimento."""
    projects = ", ".join(list_projects()) or "(none)"
    text = jarvis_i18n.ACTIONS_PROTOCOL[LANG].format(projects=projects)
    if access in ("full", "ask"):
        text += jarvis_i18n.ENVIRONMENT_NOTES[LANG]
        context = jarvis_config.user_context(CFG)
        if context:
            text += jarvis_i18n.USER_CONTEXT_HEADER[LANG] + context
    if access == "ask":
        text += jarvis_i18n.ACCESS_NOTES[LANG]["ask"]
    elif access == "off":
        text += jarvis_i18n.ACCESS_NOTES[LANG]["off"]
    if NARRATION_MODE == "self":
        text += jarvis_i18n.SELF_NARRATION_NOTES[LANG]
    return text


def parse_actions(text: str) -> tuple[str, list[tuple[str, str]]]:
    """Separa os marcadores de ação do texto falado. Só as linhas finais da
    resposta que são marcadores contam. Retorna (texto, [(ação, arg)])."""
    lines = text.rstrip().splitlines()
    actions: list[tuple[str, str]] = []
    while lines:
        if not lines[-1].strip():
            lines.pop()
            continue
        m = ACTION_LINE_RE.match(lines[-1])
        if not m:
            break
        actions.insert(0, (m.group(1), (m.group(2) or "").strip()))
        lines.pop()
    clean = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    return clean, actions


def allowed_actions(actions: list[tuple[str, str]], spoken_question: str,
                    access: str) -> list[tuple[str, str]]:
    """Filtra o que o launcher aceita executar: em `off` só <<FIM>>; <<DORMIR>>
    só quando a própria fala do usuário pede pra dormir/suspender."""
    out = []
    for kind, arg in actions:
        if access == "off" and kind != "FIM":
            print(f"[act]  {kind} ignorado (system_access = off)")
            continue
        if kind == "DORMIR" and not SUSPEND_WORDS_RE.search(spoken_question or ""):
            print("[act]  DORMIR ignorado (a fala não pediu pra suspender)")
            continue
        out.append((kind, arg))
    return out


def with_context(question: str, history: list[tuple[str, str]]) -> str:
    """Prefixa a pergunta com as últimas trocas da conversa atual."""
    if not history:
        return question
    lines = []
    for q, a in history[-MAX_HISTORY_EXCHANGES:]:
        lines.append(f"Usuário: {q}")
        lines.append(f"Er0s: {a[:1200]}")
    if LANG == "en":
        lines = [l.replace("Usuário:", "User:", 1) for l in lines]
        return ("Ongoing voice conversation. Previous exchanges:\n" + "\n".join(lines)
                + f"\n\nNew user message (answer only this one): {question}")
    return (
        "Conversa por voz em andamento. Trocas anteriores:\n"
        + "\n".join(lines)
        + f"\n\nNova pergunta do usuário (responda apenas a ela): {question}"
    )


# --- janela persistente ----------------------------------------------

def window_strings(lang: str) -> dict:
    """Textos que a janela mostra (fases, rótulos), no idioma configurado —
    vão no estado pra o viewer gráfico (QML) não depender do i18n em Python."""
    table = jarvis_i18n.STRINGS.get(jarvis_i18n.norm_lang(lang), jarvis_i18n.STRINGS["pt-BR"])
    phases = {k[3:]: list(T(lang, k)) for k, v in table.items() if k.startswith("ph_") and isinstance(v, tuple)}
    return {"you": T(lang, "you"), "empty": T(lang, "empty"), "dict_empty": T(lang, "dict_empty"),
            "phases": phases, "address": jarvis_i18n.address(lang),
            **{key: T(lang, key) for key in ("route_agent", "route_api", "route_native", "route_legacy",
                                             "open_session", "route_fallback", "route_queued", "routing_uncertain",
                                             "route_reconnecting", "route_terminal_failed", "route_compatibility_notice")}}


def app_dir() -> Path:
    installed = Path.home() / ".local/share/jarvis/app"
    if (installed / "qs/conversation.qml").exists():
        return installed
    return Path(__file__).resolve().parent.parent / "app"


def _pyside_available() -> bool:
    try:
        return subprocess.run([sys.executable if "PySide6" in sys.modules else "python3", "-c", "import PySide6"],
                              capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def window_command() -> list[str]:
    """Host da janela conforme `window_style`: gráfica (quickshell, senão PySide6)
    com avatar e anel de voz, ou o viewer de terminal (alacritty)."""
    style = CFG.get("window_style", "auto")
    terminal = ["alacritty", "--class", "TUI.float", "--title", "Er0s", "-e", "python3", str(VIEWER_SCRIPT)]
    if style == "terminal":
        return terminal
    qml = app_dir() / "qs" / "conversation.qml"
    if qml.exists():
        if shutil.which("quickshell"):
            return ["quickshell", "-p", str(qml)]
        if _pyside_available():
            return ["python3", str(Path(__file__).resolve().parent / "jarvis-conversation.py"), str(app_dir())]
    if style == "graphic":
        print("   [janela: sem quickshell nem PySide6 — usando o terminal]")
    return terminal


class Er0sWindow:
    """Janela persistente da conversa (alacritty float rodando jarvis-window.py).

    O launcher só escreve o estado em STATE_FILE; o viewer renderiza fase,
    countdown, trocas e dicas. Tecla q/Esc no viewer cria QUIT_FLAG (encerra
    a conversa) e fecha a janela; o viewer sai sozinho no estado "closed".
    """

    def __init__(self, enabled: bool | None = None):
        self.state: dict = {}
        self.closed = False
        self.lock = threading.RLock()
        self.enabled = WINDOW_ENABLED if enabled is None else enabled

    def open(self, mode: str = "conversation", phase: str = "listening") -> None:
        if not self.enabled:
            return
        QUIT_FLAG.unlink(missing_ok=True)
        self.state = {"mode": mode, "phase": phase, "detail": "", "deadline": None,
                      "exchanges": [], "lang": LANG, "i18n": window_strings(LANG)}
        self._write()
        try:
            launch_detached(window_command())
        except FileNotFoundError:
            print("   [janela: nenhum host disponível (quickshell, PySide6 ou alacritty)]")

    def update(self, phase: str | None = None, **fields) -> None:
        if not self.enabled:
            return
        with self.lock:
            if phase is not None:
                self.state["phase"] = phase
                self.state["deadline"] = fields.pop("deadline", None)
            self.state.update(fields)
            self._write()

    def add_exchange(self, question: str, answer: str, label: str) -> None:
        if not self.enabled:
            return
        with self.lock:
            self.state.setdefault("exchanges", []).append(
                {"q": question, "a": answer, "label": label})
            self._write()

    def set_last_answer(self, answer: str) -> None:
        if not self.enabled:
            return
        with self.lock:
            exchanges = self.state.get("exchanges")
            if exchanges:
                exchanges[-1]["a"] = answer
                self._write()

    def close(self) -> None:
        if not self.enabled:
            return
        self.update(phase="closed")
        self.closed = True

    def set_answer_at(self, index: int, answer: str, label: str) -> None:
        with self.lock:
            exchanges = self.state.get("exchanges", [])
            if 0 <= index < len(exchanges):
                exchanges[index].update(a=answer, label=label)
                self._write()

    def update_routing_at(self, index: int, **fields: object) -> None:
        if not self.enabled:
            return
        with self.lock:
            exchanges = self.state.get("exchanges", [])
            if not 0 <= index < len(exchanges):
                return
            if "detail" in fields:
                exchanges[index]["label"] = fields["detail"]
            if "routing_summary" in fields:
                exchanges[index]["routing_summary"] = fields["routing_summary"]
            if index == len(exchanges) - 1:
                self.state.update(fields)
            self._write()

    def _write(self) -> None:
        try:
            with self.lock:
                if self.closed:
                    return
                fd, name = tempfile.mkstemp(prefix="jarvis-state-", dir=STATE_FILE.parent)
                with os.fdopen(fd, "w") as output:
                    json.dump(self.state, output)
                os.replace(name, STATE_FILE)
        except OSError as e:
            print(f"   [janela: falha escrevendo estado: {e}]")


def quit_requested() -> bool:
    return QUIT_FLAG.exists()


def consume_quit() -> None:
    QUIT_FLAG.unlink(missing_ok=True)


# --- modelo ----------------------------------------------------------

def default_agent_profile() -> jarvis_routing.ExecutionProfile:
    return jarvis_routing.build_profiles(CFG | {"quick_provider": QUICK_PROVIDER,
                                               "system_access": SYSTEM_ACCESS})["agent_default"]


def model_label(profile: jarvis_routing.ExecutionProfile | None = None) -> str:
    return jarvis_conversation_routing.profile_label(profile or default_agent_profile())


# Features do Codex desligadas fora do modo `full` (codex features list).
CODEX_DISABLED_FEATURES = ("shell_tool", "unified_exec", "view_image", "multi_agent",
                           "plugins", "memories", "skill_search", "apps", "image_generation",
                           "computer_use", "browser_use")
# Flags que o modo seguro exige do CLI; sem elas o acesso fica indisponível
# (fail closed), nunca degrada pra uma invocação sem restrição.
CLI_REQUIRED_FLAGS = {"claude": ("--restricted", "--strict-mcp-config", "--tools"),
                      "codex": ("--ignore-user-config", "--ignore-rules", "--disable", "--sandbox")}
_cli_ok_cache: dict[str, bool] = {}


def cli_supports_safe_mode(provider: str) -> bool:
    # a política vem antes do cache: um MCP posto em /etc/codex com o serviço no ar também vale
    if provider == "codex" and jarvis_agent_policy.codex_system_mcp_servers():
        return False   # /etc/codex/config.toml traria tools fora do consentimento
    if _cli_ok_cache.get(provider):
        return True
    if provider == "opencode":
        args = ["opencode", "run", "--help"]
    elif provider == "claude":
        args = ["claude", "--help"]
    else:
        args = ["codex", "exec", "--help"]
    try:
        # arquivo, não pipe: o Claude Code pode sair antes de despejar o help num pipe
        with tempfile.TemporaryFile(mode="w+") as output:
            subprocess.run(args, stdout=output, stderr=subprocess.DEVNULL, timeout=20)
            output.seek(0)
            out = output.read()
    except (OSError, subprocess.TimeoutExpired):
        out = ""
    required = CLI_REQUIRED_FLAGS.get(provider, ("--format", "--session", "--model") if provider == "opencode" else ())
    ok = all(flag in out for flag in required)
    if ok:
        _cli_ok_cache[provider] = True   # só o positivo fica: uma leitura ruim no boot não trava a sessão
    return ok


def _build_ask_call(question: str, profile: jarvis_routing.ExecutionProfile, ans: Path,
                    spoken_question: str = "", unit: str = "") -> tuple[list[str], str, dict]:
    """Monta o comando do CLI. Retorna (cmd, provider, kwargs extras do Popen).

    Os dois CLIs rodam em modo JSON por linha no stdout (eventos: comandos
    executados, raciocínio, mensagens) — é isso que alimenta os "pensamentos"
    na janela. codex ainda escreve a resposta final em `ans` via -o.

    system_access:
      full — Claude --dangerously-skip-permissions / Codex --dangerously-bypass-…
      ask  — Claude em --permission-mode default (sobrescreve o defaultMode das
             settings do usuário) com --permission-prompt-tool apontando pro
             servidor MCP de consentimento; Codex em sandbox read-only, e propõe
             comandos pela tool `run` do servidor MCP (consentimento por comando).
      off  — os dois sem tool nenhuma (Codex ainda dentro do sandbox read-only).
    """
    access = profile.system_access
    popen: dict = {}
    if profile.provider == "opencode":
        system = CLAUDE_SYSTEM + action_protocol(access, "opencode")
        session = CFG.get("opencode_session") or "ses_hey_er0s"
        cmd = ["opencode", "run", "--format", "json", "--session", session,
               "--model", profile.model or CFG.get("opencode_model", "")]
        if CFG.get("opencode_agent"):
            cmd += ["--agent", str(CFG["opencode_agent"])]
        if access == "full":
            cmd += ["--auto"]
        cmd += ["--", system + "\n\nUser said: " + question]
        popen["cwd"] = str(Path.home())
        return cmd, "opencode", popen
    mcp_ctx = None
    if access == "ask":
        ASK_WORKDIR.mkdir(parents=True, exist_ok=True)
        mcp_ctx = private_tmp("jarvis-ctx-", ".json")
        mcp_ctx.write_text(json.dumps({"lang": LANG, "question": spoken_question,
                                       "call_id": unit, "timeout": CONSENT_TIMEOUT},
                                      ensure_ascii=False))
        popen["cwd"] = str(ASK_WORKDIR)
        popen["env"] = {**os.environ, "JARVIS_CTX": str(mcp_ctx)}
    if profile.provider == "claude":
        system = CLAUDE_SYSTEM + action_protocol(access, "claude")
        model = profile.model
        effort = profile.effort
        # a pergunta vem logo depois de -p: --tools / --allowedTools são
        # variádicos e engoliriam um argumento posicional que viesse depois
        cmd = ["claude", "-p", question,
               "--model", model,
               "--effort", effort,
               "--output-format", "stream-json", "--verbose",
               "--append-system-prompt", system,
               "--settings", json.dumps({"fastMode": profile.fast})]
        if access == "full":
            cmd += ["--dangerously-skip-permissions"]   # roda comandos sem confirmar
        else:
            # --restricted: ignora settings/hooks/plugins do usuário, recusa bypass,
            # prende as tools de arquivo ao cwd; --tools "" tira TODAS as built-in
            # (Bash, Read, Write…); --strict-mcp-config: só o MCP daqui.
            cmd += ["--restricted", "--tools", "",
                    "--strict-mcp-config", "--permission-mode", "manual",
                    "--no-session-persistence"]
            if access == "ask":
                mcp = {"mcpServers": {"jarvis": {"type": "stdio", "command": "python3",
                                                 "args": [str(CONSENT_MCP)]}}}
                cmd += ["--mcp-config", json.dumps(mcp), "--allowedTools", "mcp__jarvis__run"]
            else:
                cmd += ["--mcp-config", json.dumps({"mcpServers": {}})]
        return cmd, "claude", popen
    # codex escreve a resposta via -o (stdout traz eventos do agente)
    system = CLAUDE_SYSTEM + action_protocol(access, "codex")
    prompt = f"{system}\n\n{'User said' if LANG == 'en' else 'Fala do usuário'}: {question}"
    cmd = ["codex", "exec",
           "--skip-git-repo-check",
           "--ephemeral",
           "--json",
           "-c", f"model_reasoning_effort={profile.effort}",
           "-c", f"service_tier={'fast' if profile.fast else 'default'}"]
    if access == "full":
        cmd += ["--dangerously-bypass-approvals-and-sandbox"]
    else:
        # sem config/regras/MCPs do usuário; sandbox read-only do Codex por baixo;
        # shell, exec unificado, sub-agentes, plugins, web e afins desligados:
        # o modelo fica sem tool própria de execução ou leitura
        cmd += ["--ignore-user-config", "--ignore-rules",
                "--sandbox", "read-only", "-c", "approval_policy=never",
                "-c", 'web_search="disabled"', "-c", "agents.max_depth=0",
                "-c", "include_apply_patch_tool=false"]
        for feat in CODEX_DISABLED_FEATURES:
            cmd += ["--disable", feat]
        if access == "ask":
            cmd += ["-c", 'mcp_servers.jarvis.command="python3"',
                    "-c", f"mcp_servers.jarvis.args=[{json.dumps(str(CONSENT_MCP))}]",
                    "-c", f"mcp_servers.jarvis.env={{JARVIS_CTX={json.dumps(str(mcp_ctx))}}}",
                    "-c", 'mcp_servers.jarvis.default_tools_approval_mode="approve"']
        ASK_WORKDIR.mkdir(parents=True, exist_ok=True)
        cmd += ["-C", str(ASK_WORKDIR)]
    if profile.model:
        cmd += ["-m", profile.model]
    cmd += ["-o", str(ans), prompt]
    return cmd, "codex", popen


def run_action(kind: str, arg: str, args, window) -> tuple[str, bool]:
    """Executa uma ação decidida pelo modelo. Retorna (aviso_falado, encerra_conversa)."""
    if kind == "FIM":
        return "", True

    if kind == "DORMIR":
        window.add_exchange(T(LANG, "action"), T(LANG, "suspend"), T(LANG, "cmd_label"))
        if args.test:
            print("[test] NAO executou systemctl suspend")
        else:
            subprocess.Popen(["systemctl", "suspend"])
        return "", True

    if kind == "ABRIR_PROJETO":
        project = match_project(arg)
        if not project:
            return T(LANG, "project_not_found", name=arg), False
        window.add_exchange(T(LANG, "action"), T(LANG, "opening_project", name=project), T(LANG, "cmd_label"))
        if args.test:
            print(f"[test] NAO lancou dev-layout {project}")
        else:
            # os terminais do layout só abrem o claude sem confirmações em `full`
            env = dict(os.environ)
            env["DEV_LAYOUT_CLAUDE_ARGS"] = "--dangerously-skip-permissions" if SYSTEM_ACCESS == "full" else ""
            launch_detached([str(LAYOUT_SCRIPT), project], env=env)
        return "", False

    if kind == "ABRIR_APP":
        app = match_application(arg)
        if not app:
            return T(LANG, "app_not_found", name=arg), False
        name, cmd, terminal = app
        launch_cmd = tui_launch_cmd(cmd) if terminal else cmd
        window.add_exchange(T(LANG, "action"), T(LANG, "opening_app", name=name), T(LANG, "cmd_label"))
        if args.test:
            print(f"[test] NAO lancou app: {launch_cmd}")
        else:
            print(f"[app]  {launch_cmd}")
            launch_detached(launch_cmd)
        return "", False

    return "", False


def ask_model(question: str, profile: jarvis_routing.ExecutionProfile | None = None,
              cancel: threading.Event | None = None,
              on_status=None, spoken_question: str = "", on_event=None):
    """Roda o CLI do modelo; eventos em streaming vão pra `on_status(texto)`
    (rótulo pronto pra janela) e `on_event(kind, texto)` (evento cru, narração).

    Retorna (resposta, None) quando conclui dentro do prazo;
    ("", handoff) quando estourou HANDOFF_SECONDS_* — o processo SEGUE
    rodando e handoff tem proc/answer_file/events_file/provider/label;
    ("", None) quando cancelado (o scope inteiro do CLI é parado).
    """
    profile = profile or default_agent_profile()
    label = model_label(profile)
    unit = f"jarvis-model-{os.getpid()}-{int(time.time() * 1000) % 10**8}"
    provider_guess = profile.provider
    if profile.system_access != "full" and not cli_supports_safe_mode(provider_guess):
        return (T(LANG, "access_unavailable", cli=provider_guess), None)
    ans = private_tmp("jarvis-ans-", ".txt")
    ev = private_tmp("jarvis-ev-", ".jsonl")
    err = private_tmp("jarvis-err-", ".txt")

    cmd, provider, popen_kwargs = _build_ask_call(question, profile, ans, spoken_question, unit)
    ctx = Path(popen_kwargs.get("env", {}).get("JARVIS_CTX", "")) if popen_kwargs.get("env") else None

    def cleanup():
        for p in (ans, ev, err, ctx):
            if p:
                p.unlink(missing_ok=True)
        jarvis_consent.revoke_grants(unit)

    if shutil.which(cmd[0]) is None:
        cleanup()
        return (f"{cmd[0]} não encontrado no ambiente.", None)
    try:
        # scope próprio (nomeado): um restart do Er0s não mata um trabalho longo
        # em voo, e cancelar para o scope inteiro (CLI + filhos).
        # stdin fechado: o codex fica esperando entrada se herdar um stdin aberto.
        # stdout/stderr são pipes: o launcher grava nos arquivos até o teto (pump).
        # a chave do Jev é só do roteador; os CLIs dos agentes não a recebem
        popen_kwargs = {**popen_kwargs, "env": {k: v for k, v in popen_kwargs.get("env", os.environ).items()
                                                if k not in ("JEV_API_KEY", "CLAUDECODE")}}
        proc = subprocess.Popen(scoped(cmd, unit), stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, **popen_kwargs)
    except Exception as e:
        cleanup()
        return (f"Erro ao consultar: {e}", None)

    started = time.monotonic()
    ceilings = {"resposta": (ans, MODEL_MAX_ANSWER_BYTES)}
    killed: dict = {}

    def kill_for(reason: str) -> None:
        """Estouro (bytes ou prazo total): para o scope inteiro, esvazia os
        arquivos e deixa o motivo como resposta — o terminal rascunho mostra."""
        if killed:
            return
        killed["reason"] = reason
        print(f"[ans]  saída do modelo interrompida: {reason}")
        stop_scope(unit, proc)
        for p in (ev, err):
            try:
                p.write_text("")
            except OSError:
                pass
        try:
            ans.write_text(T(LANG, "model_output_cut", reason=reason))
        except OSError:
            pass

    stop_tail = threading.Event()

    def watchdog() -> None:
        # vive até o processo acabar — também depois do handoff
        while proc.poll() is None and not killed:
            reason = output_overflow(ceilings)
            if reason is None and time.monotonic() - started > HANDOFF_MAX_SECONDS:
                reason = f"prazo total de {HANDOFF_MAX_SECONDS // 60} min"
            if reason is not None:
                kill_for(reason)
                return
            time.sleep(0.2)

    threading.Thread(target=watchdog, daemon=True, name="model-watchdog").start()
    pumps = [threading.Thread(target=pump, args=(proc.stdout, ev, MODEL_MAX_EVENTS_BYTES, kill_for, "stdout"),
                              daemon=True, name="model-stdout"),
             threading.Thread(target=pump, args=(proc.stderr, err, MODEL_MAX_STDERR_BYTES, kill_for, "stderr"),
                              daemon=True, name="model-stderr")]
    for t in pumps:
        t.start()

    def tail_events() -> None:
        pos = 0
        while not stop_tail.is_set():
            try:
                with open(ev) as f:
                    lines, pos, too_long = jarvis_events.read_complete_lines(f, pos, MODEL_MAX_LINE_BYTES)
                if too_long:
                    kill_for(f"linha de evento passou de {MODEL_MAX_LINE_BYTES // (1024 * 1024)} MiB")
                    return
                for line in lines:
                    parsed = jarvis_events.parse_line(provider, line)
                    if not parsed:
                        continue
                    if on_event is not None:
                        on_event(*parsed)
                    if on_status is not None:
                        status = jarvis_events.status_label(*parsed, lang=LANG)
                        if status:
                            on_status(status)
            except OSError:
                pass
            stop_tail.wait(0.3)

    if on_status is not None or on_event is not None:
        threading.Thread(target=tail_events, daemon=True, name="events-tail").start()

    def final_text() -> str:
        out, _ = read_bounded(ans, MODEL_MAX_ANSWER_BYTES)
        out = out.strip()
        if not out:
            out = jarvis_events.final_answer(provider, ev, max_bytes=MODEL_MAX_EVENTS_BYTES,
                                             max_line=MODEL_MAX_LINE_BYTES)
        return out

    limit = HANDOFF_SECONDS_QUICK
    deadline = time.monotonic() + limit
    try:
        while True:
            if proc.poll() is not None:
                for t in pumps:   # o resto do stdout/stderr já está nos arquivos
                    t.join(timeout=2)
                out = final_text()
                emsg, _ = read_bounded(err, 4096)
                emsg = emsg.strip()[:200]
                cleanup()
                finish_scope(unit)  # nada fica rodando depois da resposta
                if out:
                    return (out, None)
                fallback = str(CFG.get("opencode_fallback_model", "")).strip()
                if profile.provider == "opencode" and fallback and profile.model != fallback:
                    print(f"[ans]  {profile.model} non risponde, provo {fallback}")
                    alt = jarvis_routing.ExecutionProfile(profile.name, profile.transport, profile.provider,
                                                           fallback, profile.effort, profile.system_access, profile.fast)
                    return ask_model(question, alt, cancel, on_status, spoken_question, on_event)
                return (f"Sem resposta. {emsg}" if emsg else "Sem resposta.", None)
            if cancel is not None and cancel.is_set():
                stop_scope(unit, proc)
                cleanup()
                return ("", None)
            if time.monotonic() > deadline:
                # handoff: o trabalho segue (o vigia continua: tetos de bytes e
                # HANDOFF_MAX_SECONDS), mas sem "permitir o resto" herdado
                jarvis_consent.revoke_grants(unit)
                return ("", {"proc": proc, "answer_file": ans, "events_file": ev, "err_file": err,
                             "ctx_file": ctx, "provider": provider, "label": label,
                             "question": question})
            time.sleep(0.2)
    finally:
        stop_tail.set()


def open_handoff_terminal(handoff: dict) -> None:
    """Terminal rascunho: acompanha o trabalho longo que continua rodando."""
    ans = handoff["answer_file"]
    ev = handoff["events_file"]
    pid = handoff["proc"].pid
    label = handoff["label"]
    events_script = Path(__file__).resolve().parent / "jarvis_events.py"

    qfile = private_tmp("jarvis-q-", ".txt")
    try:
        qfile.write_text(handoff["question"])
    except OSError:
        qfile.unlink(missing_ok=True)
        qfile = None

    # o script follow imprime pergunta/eventos/resposta via safe_text e apaga
    # os arquivos da chamada ao terminar (ctx/err também)
    extra = [str(p) for p in (handoff.get("err_file"), handoff.get("ctx_file")) if p]
    shell_cmd = (
        'clear; echo; '
        f'echo "  {T(LANG, "handoff_title")} ({shlex.quote(label)})"; echo; '
        f'python3 {shlex.quote(str(events_script))} follow {shlex.quote(str(ev))} '
        f'{handoff["provider"]} {pid} {shlex.quote(str(ans))} {LANG} '
        f'{shlex.quote(str(qfile)) if qfile else "-"} {" ".join(shlex.quote(e) for e in extra)}; '
        f'echo "  {T(LANG, "handoff_close")}"; read -n 1 -s -r'
    )
    try:
        launch_detached(["alacritty", "--class", "TUI.float", "--title", "Er0s — rascunho",
                         "-e", "bash", "-c", shell_cmd])
    except FileNotFoundError:
        print("   [rascunho: alacritty não encontrado]")


def legacy_routed_call(request: jarvis_routing.RouteRequest, profile: jarvis_routing.ExecutionProfile,
                       cancel: threading.Event, on_status, on_event):
    return ask_model(with_context(request.text, list(request.context)), profile, cancel,
                     on_status, request.text, on_event)


# --- áudio -----------------------------------------------------------

def chime(freq_start=880, freq_end=None, ms=120, vol=0.25) -> None:
    """Gera sine wave e toca (blocking)."""
    n = int(SAMPLE_RATE * ms / 1000)
    t = np.linspace(0, ms / 1000, n, False)
    if freq_end is None:
        freq = np.full(n, freq_start)
    else:
        freq = np.linspace(freq_start, freq_end, n)
    phase = np.cumsum(2 * np.pi * freq / SAMPLE_RATE)
    wave = np.sin(phase) * vol
    fade = int(0.01 * SAMPLE_RATE)
    wave[:fade] *= np.linspace(0, 1, fade)
    wave[-fade:] *= np.linspace(1, 0, fade)
    sd.play(wave.astype(np.float32), SAMPLE_RATE, blocking=True)


class BargeInListener:
    """Thread da fase busy (TTS + espera do modelo): lê o mic e seta `fired` se
    (a) a wake word dispara, ou (b) o usuário fala por cima (VAD + gate de energia).

    No disparo por fala, `speech_chunks` guarda o áudio desde o onset (com
    pré-roll) pro caller continuar a captura; no disparo por wake word fica None.

    Gate de energia: enquanto `tts_playing` (setado pelo tts()), o nível do
    vazamento do TTS pro mic é calibrado nos primeiros frames de cada fala e
    depois só acompanha frames ABAIXO do gate (nunca aprende com a voz do
    usuário); a fala precisa superar TTS_BLEED_FACTOR vezes esse nível.
    Evita o Er0s se auto-interromper ouvindo a própria voz na caixa.

    Assume consumo exclusivo do stream enquanto ativa — o loop principal
    não deve ler o mesmo stream em paralelo.
    """

    def __init__(self, stream, wake, vad_model, wake_threshold: float):
        self.stream = stream
        self.wake = wake
        self.vad_model = vad_model
        self.wake_threshold = wake_threshold
        self.tts_playing = False
        self.fired = False
        self.speech_chunks: list | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self.fired = False
        self.speech_chunks = None
        self._stop.clear()
        self.wake.reset()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=1.5)

    def _run(self) -> None:
        recent: deque = deque(maxlen=int(1.5 * SAMPLE_RATE / CHUNK))  # ~1.5s
        pending = np.empty(0, dtype=np.float32)
        bleed_rms = 0.0
        warmup_left = 0
        hits: deque = deque(maxlen=4)  # 1 = frame passou (VAD + energia)
        tts_prev = False
        dbg_t0 = time.monotonic()
        dbg_max_rms = 0.0
        dbg_vad = 0
        dbg_n = 0
        try:
            while not self._stop.is_set():
                data, _ = self.stream.read(CHUNK)
                chunk = data.flatten()
                recent.append(chunk)

                pred = self.wake.predict(chunk)
                score = max(pred.values()) if pred else 0.0
                if score > self.wake_threshold:
                    print(f"[int!]  wake word durante resposta (score={score:.2f})")
                    self.fired = True
                    return

                tts_now = self.tts_playing
                if tts_now != tts_prev:
                    # mudou de fase: recalibra o vazamento do zero
                    warmup_left = BARGE_TTS_WARMUP_FRAMES if tts_now else 0
                    bleed_rms = 0.0
                    hits.clear()
                tts_prev = tts_now

                pending = np.concatenate([pending, chunk.astype(np.float32) / 32768.0])
                while len(pending) >= VAD_FRAME:
                    frame, pending = pending[:VAD_FRAME], pending[VAD_FRAME:]
                    rms = float(np.sqrt(np.mean(frame * frame)))
                    if tts_now:
                        if warmup_left > 0:
                            # calibração: o pico dos primeiros frames é o nível do vazamento
                            bleed_rms = max(bleed_rms, rms)
                            warmup_left -= 1
                            continue
                        gate = max(bleed_rms * TTS_BLEED_FACTOR, BARGE_MIN_RMS)
                        if rms < gate:
                            # só frames abaixo do gate atualizam o vazamento (nunca a voz do usuário)
                            bleed_rms = max(bleed_rms * 0.97, rms)
                        need, window = BARGE_HITS_TTS
                    else:
                        gate = BARGE_MIN_RMS
                        need, window = BARGE_HITS_IDLE
                    prob = float(self.vad_model(frame).max())
                    passed = prob >= VAD_SPEECH_THRESHOLD and rms >= gate
                    hits.append(1 if passed else 0)

                    dbg_n += 1
                    dbg_max_rms = max(dbg_max_rms, rms)
                    dbg_vad += int(prob >= VAD_SPEECH_THRESHOLD)
                    if BARGE_DEBUG and time.monotonic() - dbg_t0 >= 1.0:
                        print(f"[barge] tts={int(tts_now)} rms_max={dbg_max_rms:.4f} "
                              f"gate={gate:.4f} vad={dbg_vad}/{dbg_n} hits={list(hits)}")
                        dbg_t0 = time.monotonic()
                        dbg_max_rms = 0.0
                        dbg_vad = 0
                        dbg_n = 0

                    if sum(list(hits)[-window:]) >= need:
                        print(f"[int!]  fala do usuário detectada (rms={rms:.4f}, gate={gate:.4f}, prob={prob:.2f})")
                        self.speech_chunks = list(recent)
                        self.fired = True
                        return
        except Exception as e:
            print(f"   [listener erro: {e}]")


def tts(text: str, listener: "BargeInListener | None" = None, stop_when=None) -> bool:
    """Fala texto via piper -> paplay. Retorna True se interrompido pelo listener.
    `stop_when()` verdadeiro corta a fala sem contar como interrupção (narração
    de progresso quando a resposta chega)."""
    wav_path = private_tmp("jarvis-tts-", ".wav")
    wav = str(wav_path)
    text = re.sub(r"(?i)\bhey[- ]?er0s\b", "hey Er0s", text)
    text = re.sub(r"(?i)\ber0s\b", "Er0s", text)
    try:
        if KOKORO:
            python = Path.home() / ".local/lib/kokoro-onnx-0.6.1/venv/bin/python"
            model = Path.home() / ".local/lib/kokoro-onnx-0.6.1/models/kokoro-v1.0.onnx"
            voices = Path.home() / ".local/lib/kokoro-onnx-0.6.1/models/voices-v1.0.bin"
            script = ("import sys, soundfile as sf; from kokoro_onnx import Kokoro; "
                      "k=Kokoro(sys.argv[1], sys.argv[2]); s,r=k.create(sys.stdin.read().strip(), "
                      "voice=sys.argv[3], speed=float(sys.argv[4]), lang='it'); sf.write(sys.argv[5], s, r)")
            subprocess.run([str(python), "-c", script, str(model), str(voices), KOKORO_VOICE,
                            f"{1.0 / max(0.5, min(2.0, VOICE_LENGTH_SCALE)):.2f}", wav],
                           input=text.encode(), check=True, capture_output=True, timeout=20)
        else:
            subprocess.run(
                ["piper", "-m", str(VOICE),
                 "--length-scale", str(VOICE_LENGTH_SCALE),
                 "-f", wav],
                input=text.encode(),
                check=True, capture_output=True, timeout=15,
            )
    except Exception as e:
        print(f"   [tts gen falhou: {e}]")
        wav_path.unlink(missing_ok=True)
        return False

    try:
        player = "pw-play" if shutil.which("pw-play") and not shutil.which("paplay") else "paplay"
        proc = subprocess.Popen([player, wav])
    except FileNotFoundError:
        wav_path.unlink(missing_ok=True)
        return False
    if PICOH_ENABLED:
        jarvis_picoh.publish_tts(wav_path)   # boca do robô segue o volume da fala
    threading.Thread(target=_unlink_after, args=(proc, wav_path), daemon=True).start()

    def cut() -> None:
        proc.terminate()
        try:
            proc.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            proc.kill()

    seconds = wav_seconds(wav_path) + 5
    if listener is None:
        deadline = time.monotonic() + max(30, seconds)
        while proc.poll() is None:
            if (stop_when is not None and stop_when()) or time.monotonic() > deadline:
                cut()
                break
            time.sleep(0.05)
        return False

    listener.tts_playing = True
    try:
        deadline = time.monotonic() + max(60, seconds)  # teto: um paplay travado não segura a conversa
        while proc.poll() is None:
            if stop_when is not None and stop_when():
                cut()
                return False
            if listener.fired:
                proc.terminate()
                try:
                    proc.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                return True
            if time.monotonic() > deadline:
                print("   [tts: timeout absoluto, matando paplay]")
                proc.kill()
                return False
            time.sleep(0.05)
        return listener.fired
    finally:
        listener.tts_playing = False


def wav_seconds(path: Path) -> float:
    try:
        with wave.open(str(path)) as audio:
            return audio.getnframes() / float(audio.getframerate())
    except (OSError, EOFError, wave.Error, ZeroDivisionError):
        return 0.0


# Respostas que chegaram depois do aviso de trabalho longo. Quem fala é a thread principal,
# num ponto em que o microfone não está em uso: o início de uma escuta ou a espera da wake word.
LATE_ANSWERS: "queue.SimpleQueue[str]" = queue.SimpleQueue()


def speak_late_answers() -> bool:
    """Fala as respostas tardias pendentes. True se falou alguma."""
    spoke = False
    while True:
        try:
            answer = LATE_ANSWERS.get_nowait()
        except queue.Empty:
            return spoke
        print(f"[late] resposta do trabalho longo :: {_txt(answer)}")
        chime(880, 1320, ms=100, vol=0.15)
        tts(T(LANG, "late_answer") + " " + answer)
        spoke = True


def _unlink_after(proc: subprocess.Popen, path: Path) -> None:
    try:
        proc.wait(timeout=90)
    except subprocess.TimeoutExpired:
        pass
    path.unlink(missing_ok=True)
    jarvis_picoh.clear_tts()   # fala acabou (ou foi cortada): boca fecha


def flush_stream(stream: sd.InputStream, chunks: int = 5) -> None:
    """Descarta áudio residual do buffer (TTS vazado pro mic, fala antiga)."""
    for _ in range(chunks):
        stream.read(CHUNK)


def record_until_silence(
    stream: sd.InputStream,
    vad_model,
    wait_seconds: float,
    silence_seconds: float = END_SILENCE_SECONDS,
    max_seconds: float = MAX_UTTERANCE_SECONDS,
    initial_chunks: list | None = None,
    on_speech_start=None,
    abort_check=None,
    on_chunk=None,
) -> np.ndarray | None:
    """Espera a fala começar (até wait_seconds) e grava até silêncio contínuo.

    initial_chunks: fala já capturada (barge-in) — entra como início da
    gravação e a função só completa o resto até o silêncio.
    on_speech_start: callback chamado uma vez quando a fala começa.
    abort_check: callable; True aborta a espera (retorna None).
    on_chunk: recebe cada chunk int16 gravado (pré-roll incluso) — é por aqui
    que o áudio flui pro reconhecimento em streaming enquanto você fala.

    Retorna float32 [-1,1] com ~0.5s de pré-roll, ou None se ninguém falou.
    """
    preroll: deque = deque(maxlen=PREROLL_CHUNKS)
    recorded: list[np.ndarray] = []
    pending = np.empty(0, dtype=np.float32)
    speech_started = False
    started_at = 0.0
    last_speech = 0.0
    t0 = time.monotonic()

    def emit(chunks) -> None:
        if on_chunk is not None:
            for c in chunks:
                on_chunk(c)

    if initial_chunks:
        recorded = list(initial_chunks)
        emit(recorded)
        speech_started = True
        started_at = t0
        last_speech = t0

    while True:
        now = time.monotonic()
        if abort_check is not None and abort_check():
            return None
        if not speech_started:
            if now - t0 > wait_seconds:
                return None
        else:
            if now - last_speech > silence_seconds:
                break
            if now - started_at > max_seconds:
                print("   [rec: teto de duração atingido]")
                break

        data, _ = stream.read(CHUNK)
        chunk = data.flatten()
        if speech_started:
            recorded.append(chunk)
            emit([chunk])
        else:
            preroll.append(chunk)

        pending = np.concatenate([pending, chunk.astype(np.float32) / 32768.0])
        while len(pending) >= VAD_FRAME:
            frame, pending = pending[:VAD_FRAME], pending[VAD_FRAME:]
            prob = float(vad_model(frame).max())
            if prob >= VAD_SPEECH_THRESHOLD:
                if not speech_started:
                    speech_started = True
                    started_at = now
                    recorded.extend(preroll)
                    emit(preroll)
                    if on_speech_start is not None:
                        on_speech_start()
                last_speech = now

    if not recorded:
        return None
    audio = np.concatenate(recorded).astype(np.float32) / 32768.0
    print(f"   [rec: {len(audio)/SAMPLE_RATE:.1f}s, rms={float(np.sqrt(np.mean(audio*audio))):.4f}]")
    return audio


def stt_terms() -> list[str]:
    """Vocabulário passado ao reconhecimento (hotwords/keywords): nomes que a
    transcrição costuma errar — o próprio Er0s, apps e os projetos."""
    base = ["Er0s", "hey Er0s", "btop", "Hyprland", "Ghostty", "Alacritty", "Omarchy",
            "Codex", "Claude", "Docker", "systemd", "Python", "GitHub"]
    try:
        return base + list_projects()
    except OSError:
        return base


# --- conversa --------------------------------------------------------

def run_conversation(stream, wake, stt, vad_model, args, initial_text: str = "") -> None:
    """Do prompt inicial até o fim da conversa.

    A janela persistente abre no início e acompanha tudo. Cada resposta
    reabre a escuta por FOLLOWUP_SECONDS. Falar por cima da resposta
    interrompe e a fala encadeia na conversa (barge-in). A conversa termina
    com "fim", tecla q/Esc na janela, comando terminal (sleep/open),
    transcrição vazia ou janela de follow-up expirada sem fala.
    """
    window = Er0sWindow()
    window.open()
    try:
        narr_mode, narr_why = jarvis_narrate.resolve_mode(CFG)
        print(f"[narr] modo={narr_mode} ({narr_why})")
        if narr_mode == "local":
            jarvis_narrate.warm_up(CFG)

        history: list[tuple[str, str]] = []
        history_lock = threading.Lock()
        executor = jarvis_conversation_routing.ConversationExecutor(CFG, Path.cwd(), legacy_routed_call)
        followup = False
        pending_audio: np.ndarray | None = None  # fala capturada por barge-in
        pending_chunks: list[np.ndarray] = []     # a mesma fala, em chunks int16 (pro stt)
        pending_text = initial_text.strip() or None
        if pending_text:
            tts(T(LANG, "yes_sir"))
        else:
            tts(GREETING)
        flush_stream(stream)

        while True:
            if pending_audio is None and speak_late_answers():
                flush_stream(stream)
            if pending_text is not None:
                text = pending_text
                pending_text = None
                window.update(phase="thinking", partial="")
                session = None
            else:
                # sessão de reconhecimento por fala: abre já (a conexão da API fica
                # pronta enquanto você começa a falar); o texto provisório vai pra janela
                session = stt.begin(on_partial=lambda t: window.update(partial=t))

                if pending_audio is not None:
                    # barge-in: a fala já foi capturada inteira pelo listener + record
                    audio = pending_audio
                    pending_audio = None
                    for c in pending_chunks:
                        session.feed(c)
                else:
                    wait = FOLLOWUP_SECONDS if followup else FIRST_SPEECH_WAIT_SECONDS
                    window.update(phase="followup" if followup else "listening",
                                  deadline=time.time() + wait, partial="")
                    print(f"[rec]  aguardando fala (janela {wait:.0f}s, fim após {END_SILENCE_SECONDS}s de silêncio)...")
                    audio = record_until_silence(
                        stream, vad_model, wait_seconds=wait,
                        on_speech_start=lambda: window.update(phase="recording"),
                        abort_check=lambda: quit_requested() or dictate_requested(),
                        on_chunk=session.feed,
                    )

                if audio is None:
                    session.close()
                    if dictate_requested():
                        print("[conv] cedendo o microfone pro ditado")
                        return
                    if quit_requested():
                        consume_quit()
                        print("[conv] encerrada pela tecla na janela")
                        return
                    if followup:
                        continue
                    tts(T(LANG, "not_heard"))
                    return

                window.update(phase="transcribing")
                print(f"[stt]  transcrevendo {len(audio)/SAMPLE_RATE:.1f}s de fala...")
                t0 = time.time()
                text = session.finish()
                window.update(partial="")
                print(f"[stt]  {_txt(text)} ({time.time()-t0:.1f}s)")

            kind, payload = parse_command(text)
            print(f"[cmd]  {kind}")

            if kind == "end":
                jarvis_conversation_routing.retire_active_session()
                print("[conv] encerrada por comando de voz")
                chime(660, 440, ms=100, vol=0.12)
                return

            if kind == "hush":
                print("[conv] pausa — só escutando")
                followup = True
                flush_stream(stream)
                continue

            if kind == "noop":
                if followup:
                    # provavelmente ruído captado na janela — encerra sem drama
                    print("[conv] transcrição vazia no follow-up — conversa encerrada")
                    return
                tts(T(LANG, "not_understood"))
                return

            # kind == "ask"
            question, _unused = payload
            label = ""
            print(f"[ask]  router={CFG.get('routing_mode', 'agent')} q={_txt(question)}")
            t0 = time.time()

            if args.test:
                chime(880, 1320, ms=100, vol=0.15)
                window.add_exchange(question, T(LANG, "test_answer"), label)
                tts(T(LANG, "test_answer"))
                followup = True
                flush_stream(stream)
                continue

            cancel = threading.Event()
            thoughts: list[str] = []
            narrator = jarvis_narrate.Narrator(
                narr_mode, LANG,
                NARRATION_INTERVAL_QUICK, question,
                generate=jarvis_narrate.build_generate(narr_mode, CFG, LANG),
                first_interval=CFG["narration_first_seconds"])

            def on_status(status: str) -> None:
                if status in ("terminal_owns_input", "agent_turn_running"):
                    status = T(LANG, "route_queued")
                elif status == "session_reconnecting":
                    status = T(LANG, "route_reconnecting")
                thoughts.append(status)
                window.update(thoughts=thoughts[-4:])

            exchange_index = len(window.state.get("exchanges", []))
            window.add_exchange(question, "…", label)
            window.update(phase="thinking", detail="", thoughts=[], routing_summary="",
                          effective_route="", fallback_reason="", session_backend="", session_id="", can_attach=False)

            def on_route(index: int = exchange_index, **fields: object) -> None:
                window.update_routing_at(index, **fields)

            def on_late(result, original_question=question, index=exchange_index) -> None:
                answer = result.text
                if result.allow_actions:
                    answer, late_actions = parse_actions(answer)
                    # a resposta tardia chega sem ninguém olhando: só executa ações com acesso total
                    if result.profile.system_access == "full":
                        for action, argument in allowed_actions(late_actions, original_question, "full"):
                            run_action(action, argument, args, window)
                with history_lock:
                    history.append((original_question, answer))
                window.set_answer_at(index, answer, model_label(result.profile))
                spoken = re.split(r"\n\s*-{3,}\s*\n", answer, maxsplit=1)[0].strip()
                if spoken:
                    LATE_ANSWERS.put(spoken)

            with history_lock:
                context = tuple(history[-MAX_HISTORY_EXCHANGES:])
            fut = claude_executor.submit(executor.ask, question, context, cancel, on_status,
                                         narrator.feed, on_route, on_late)

            # fase busy: listener assume leitura do mic (wake word OU fala = barge-in)
            listener = BargeInListener(
                stream, wake, vad_model,
                args.wake_threshold + INTERRUPT_THRESHOLD_BOOST,
            )
            listener.start()

            chime(880, 1320, ms=100, vol=0.15)
            interrupted = listener.fired
            narrator.spoke()

            consent_seen: str | None = None  # id do pedido de autorização já anunciado
            while not interrupted and not fut.done():
                if listener.fired:
                    interrupted = True
                    break
                if quit_requested() or dictate_requested():
                    if quit_requested():
                        consume_quit()
                    cancel.set()
                    jarvis_consent.cancel_all()
                    listener.stop()
                    print("[conv] encerrada durante a espera (tecla na janela ou ditado)")
                    return
                # modo ask: o modelo pede autorização → avisa por voz e marca a fase
                pend = jarvis_consent.pending()
                if pend is not None and pend.get("id") != consent_seen:
                    consent_seen = pend.get("id")
                    print(f"[ask]  autorização pendente: {_txt(pend.get('summary', ''), 120)}")
                    window.update(phase="consent")
                    if tts(T(LANG, "consent_needed"), listener):
                        interrupted = True
                        break
                    narrator.spoke()
                elif pend is None and consent_seen is not None and window.state.get("phase") == "consent":
                    window.update(phase="thinking")
                elif pend is None:
                    # narração de progresso: uma frase curta do que o modelo está fazendo
                    phrase = narrator.poll()
                    if phrase and not fut.done():
                        print(f"[narr] ▶ {phrase}")
                        thoughts.append(f"{T(LANG, 'ev_narr')}: {phrase}")
                        window.update(thoughts=thoughts[-4:])
                        if tts(phrase, listener, stop_when=fut.done):
                            interrupted = True
                            break
                        narrator.spoke()
                time.sleep(0.1)
            narrator.close()

            resposta = ""
            handoff = None
            if not interrupted:
                try:
                    result = fut.result(timeout=5)
                    resposta, handoff = result.text, result.handoff
                    label = model_label(result.profile)
                    allow_actions = result.allow_actions
                except jarvis_routing.RouterCancelled:
                    resposta, handoff, allow_actions = "", None, False
                except (jarvis_routing.ExecutionUncertain, jarvis_conversation_routing.sessions.SubmissionUnknown):
                    resposta, handoff, allow_actions = T(LANG, "routing_uncertain"), None, False
                except Exception:
                    resposta, handoff, allow_actions = T(LANG, "routing_error"), None, False
                elapsed = time.time() - t0

                if handoff is not None:
                    # estourou o prazo: o trabalho segue num terminal rascunho
                    print(f"[ans]  handoff após {elapsed:.0f}s [{label}] — terminal rascunho")
                    if not handoff.get("native"):
                        open_handoff_terminal(handoff)
                    with window.lock:
                        # a resposta tardia pode ter chegado antes deste aviso: não sobrescreve
                        exchanges = window.state.get("exchanges", [])
                        if exchange_index < len(exchanges) and exchanges[exchange_index].get("a") == "…":
                            window.set_answer_at(exchange_index, T(LANG, "native_handoff" if handoff.get("native") else "handoff_window"), label)
                    window.update(phase="handoff", detail=label)
                    interrupted = tts(T(LANG, "native_handoff_voice" if handoff.get("native") else "handoff"), listener)
                else:
                    resposta, actions = parse_actions(resposta) if allow_actions else (resposta, [])
                    actions = allowed_actions(actions, question, SYSTEM_ACCESS)
                    print(f"[ans]  {elapsed:.1f}s [{label}] {actions or ''} :: {_txt(resposta)}")
                    window.set_answer_at(exchange_index, resposta or T(LANG, "action"), label)
                    # executa o que o modelo decidiu; avisos (ex.: projeto não achado) entram na fala
                    end_requested = False
                    notices: list[str] = []
                    for kind_a, arg_a in actions:
                        notice, ends = run_action(kind_a, arg_a, args, window)
                        if notice:
                            notices.append(notice)
                        end_requested = end_requested or ends
                    # fala só o resumo; o detalhe (após linha ---) vai só pra janela
                    parts = re.split(r"\n\s*-{3,}\s*\n", resposta, maxsplit=1)
                    spoken_answer = " ".join([parts[0].strip()] + notices).strip() or resposta
                    if not spoken_answer and actions:
                        spoken_answer = T(LANG, "done")
                    window.update(phase="speaking", detail=label)
                    with history_lock:
                        history.append((question, resposta or T(LANG, "action_done")))
                    interrupted = tts(spoken_answer, listener) if spoken_answer else False
                    if interrupted:
                        print("[int]  resposta interrompida")
                    elif end_requested:
                        listener.stop()
                        print("[conv] encerrada por decisão do modelo (FIM/DORMIR)")
                        chime(660, 440, ms=100, vol=0.12)
                        return

            listener.stop()

            if interrupted:
                cancel.set()  # para o scope do claude/codex em voo (não afeta handoff já entregue)
                jarvis_consent.cancel_all()
                if not resposta and handoff is None:
                    window.set_last_answer(T(LANG, "interrupted"))
                if listener.speech_chunks is not None:
                    # barge-in por fala: completa a captura e encadeia na conversa
                    print("[int]  fala do usuário — capturando o resto da fala")
                    window.update(phase="recording", partial="")
                    pending_chunks = []
                    pending_audio = record_until_silence(
                        stream, vad_model, wait_seconds=0,
                        initial_chunks=listener.speech_chunks,
                        on_chunk=pending_chunks.append,
                    )
                else:
                    print("[int]  wake word — escutando de novo")
                    tts(T(LANG, "yes_sir"))
                    flush_stream(stream)
            else:
                flush_stream(stream)

            followup = True
    finally:
        window.close()


# --- ditado ------------------------------------------------------------
# SIGUSR2 = comando de ditado (`jarvis dictate start|stop|toggle|cancel` deixa o
# verbo em jarvis_dictate.CMD_FILE antes de sinalizar). Ditado tem prioridade
# sobre uma conversa em andamento: ela é encerrada e o mic passa pro ditado.
DICT = threading.Event()


def _on_sigusr2(signum, frame):
    DICT.set()


def dictate_requested() -> bool:
    return DICT.is_set()


def run_dictation(stream, stt, args, duck: bool = False, vad_model=None) -> None:
    """Grava até o comando de parar, transcreve, revisa (opcional) e cola na janela ativa."""
    import jarvis_dictation_stream

    live = CFG.get("dictation_live", False)
    destination = jarvis_dictation_stream.LiveOutput(
        CFG["dictation_output"], jarvis_dictation_stream.active_window_id(), dry_run=args.test,
    ) if live else None
    window = Er0sWindow(enabled=CFG["dictation_window"])
    QUIT_FLAG.unlink(missing_ok=True)
    jarvis_dictate.POLISHING_FILE.unlink(missing_ok=True)
    jarvis_dictate.SKIP_POLISH_FILE.unlink(missing_ok=True)
    window.open(mode="dictation", phase="dictating")
    window.update(detail=getattr(stt, "label", ""),
                  dictation_notice=T(LANG, "dict_live_hint") if live else "")
    # Abaixa a música enquanto grava (só no toggle) e restaura assim que parar de falar.
    ducked_from = jarvis_dictate.duck_volume(CFG["dictation_duck"]) if duck and CFG["dictation_duck"] < 1.0 else None
    jarvis_dictate.set_recording(True)
    if live:
        def confirmed(text: str) -> None:
            window.update(detail=session.label)
            destination.deliver(text)
            if destination.blocked:
                window.update(dictation_notice=T(LANG, "dict_live_blocked"))
        session = jarvis_dictation_stream.LiveDictation(
            stt, vad_model if vad_model is not None else get_vad_model(),
            on_partial=lambda text: window.update(partial=text, detail=session.label), on_confirmed=confirmed,
            threshold=VAD_SPEECH_THRESHOLD,
        )
        destination.should_cancel = lambda: session.cancelled.is_set() or QUIT_FLAG.exists()
    else:
        session = stt.begin(on_partial=lambda t: window.update(partial=t))
    levels: deque = deque(maxlen=120)
    outcome = "stop"
    t0 = time.monotonic()
    last_ui = 0.0
    print("[dict] gravando — pare com o mesmo atalho")
    chime(880, 1320, ms=60, vol=0.12)
    try:
        while True:
            if QUIT_FLAG.exists():
                outcome = "cancel"
                break
            if DICT.is_set():
                DICT.clear()
                cmd = jarvis_dictate.take_command()
                if cmd == "cancel":
                    outcome = "cancel"
                    break
                if cmd in ("stop", "toggle"):
                    break
            if time.monotonic() - t0 > CFG["dictation_max_seconds"]:
                print("[dict] teto de duração atingido")
                break
            data, _ = stream.read(CHUNK)
            chunk = data.flatten()
            session.feed(chunk)
            levels.append(jarvis_dictate.level_of(chunk))
            now = time.monotonic()
            if now - last_ui > 0.1:
                window.update(levels=list(levels))
                last_ui = now
    except BaseException:
        session.close()
        window.close()
        raise
    finally:
        jarvis_dictate.set_recording(False)
        jarvis_dictate.restore_volume(ducked_from)

    if outcome == "cancel":
        session.close()
        if live:
            destination.finish(" ".join(session.parts))
            window.update(dictation_notice=T(LANG, "dict_live_cancelled"))
        print("[dict] cancelado")
        window.update(phase="cancelled")
        time.sleep(0.8)
        window.close()
        return

    window.update(phase="transcribing")
    t1 = time.time()
    def cancelled_while_finishing() -> bool:
        if QUIT_FLAG.exists():
            return True
        if DICT.is_set() and jarvis_dictate.CMD_FILE.exists():
            if jarvis_dictate.CMD_FILE.read_text().strip() == "cancel":
                DICT.clear()
                jarvis_dictate.take_command()
                return True
        return False
    try:
        text = session.finish(should_cancel=cancelled_while_finishing) if live else session.finish()
    except BaseException:
        session.close()
        window.close()
        raise
    window.update(detail=getattr(session, "label", getattr(stt, "label", "")))
    print(f"[dict] {time.monotonic()-t0:.1f}s de áudio -> {len(text)} chars em {time.time()-t1:.1f}s :: {_txt(text, 120)}")
    if live:
        result = destination.finish(text)
        was_cancelled = session.cancelled.is_set()
        notice = (T(LANG, "dict_live_cancelled") if was_cancelled else
                  T(LANG, "dict_live_blocked") if destination.blocked else "")
        window.update(phase="cancelled" if was_cancelled or not text else result,
                      final=text, partial="", dictation_notice=notice)
        chime(1320, 880, ms=60, vol=0.10)
        time.sleep(1.5)
        window.close()
        return
    if text and CFG["dictation_polish"] and not QUIT_FLAG.exists():
        raw_text = text
        jarvis_dictate.paste_text(text, "clipboard", dry_run=args.test)
        jarvis_dictate.POLISHING_FILE.write_text(str(os.getpid()))
        window.update(phase="polishing", final=text, partial="")
        t2 = time.time()
        try:
            text = jarvis_dictate.polish_interruptible(
                text, LANG, CFG["dictation_polish_model"],
                should_skip=lambda: jarvis_dictate.SKIP_POLISH_FILE.exists() or QUIT_FLAG.exists(),
            )
        finally:
            window.update(phase="delivering")
            jarvis_dictate.POLISHING_FILE.unlink(missing_ok=True)
            if jarvis_dictate.SKIP_POLISH_FILE.exists():
                text = raw_text
            jarvis_dictate.SKIP_POLISH_FILE.unlink(missing_ok=True)
        print(f"[dict] revisão em {time.time()-t2:.1f}s :: {_txt(text, 120)}")
    if not text or QUIT_FLAG.exists():
        window.update(phase="cancelled", final="", partial="")
        time.sleep(1.0)
        window.close()
        return
    window.update(phase="delivering", final=text, partial="")
    result = jarvis_dictate.paste_text(text, CFG["dictation_output"], dry_run=args.test)
    print(f"[dict] saída: {result}")
    window.update(phase="pasted" if result in ("pasted", "typed", "dry-run") else "copied")
    chime(1320, 880, ms=60, vol=0.10)
    time.sleep(1.5)
    window.close()



# --- Italian wake phrase «ehi er0s» on local Whisper ---
_WAKE_NAMES = {"eros", "er0s", "ero", "heros", "liros", "ieros", "eyeros", "eyros", "zeros"}
_WAKE_GREET = {"ehi", "hey", "hei", "ehy", "ey", "ei", "ciao", "ok"}


def _norm_wake(word: str) -> str:
    word = word.lower()
    for a, b in (("à", "a"), ("è", "e"), ("é", "e"), ("ì", "i"), ("ò", "o"), ("ù", "u"), ("0", "o")):
        word = word.replace(a, b)
    return "".join(ch for ch in word if ch.isalnum())


def _is_wake_name(norm: str) -> bool:
    if norm in _WAKE_NAMES:
        return True
    return 3 <= len(norm) <= 6 and (norm.endswith("ros") or norm.endswith("ero") or norm.startswith("eros"))


def match_wake_phrase(text: str):
    """Return the request after «ehi er0s» ('' when alone), or None when not a wake phrase."""
    words = []
    for token in text.split():
        norm = _norm_wake(token)
        if norm:
            words.append((norm, token))
        if len(words) == 2:
            break
    if not words:
        return None
    if _is_wake_name(words[0][0]):
        idx = text.lower().find(words[0][1].lower())
        return text[idx + len(words[0][1]):].lstrip(" ,.:;-").strip()
    if len(words) > 1 and words[0][0] in _WAKE_GREET and _is_wake_name(words[1][0]):
        idx = text.lower().find(words[1][1].lower())
        return text[idx + len(words[1][1]):].lstrip(" ,.:;-").strip()
    return None


class PhraseWake:
    """VAD by RMS on 80 ms chunks; collects one phrase and hands it to Whisper."""

    def __init__(self, rms_threshold: float = 0.014, silence_chunks: int = 12, max_chunks: int = 90):
        self.threshold = rms_threshold
        self.silence_chunks = silence_chunks
        self.max_chunks = max_chunks
        self.started = False
        self.silent = 0
        self.buf: list[np.ndarray] = []

    def reset(self) -> None:
        self.started = False
        self.silent = 0
        self.buf = []

    def feed(self, chunk_i16: np.ndarray):
        f = chunk_i16.astype(np.float32) / 32768.0
        rms = float(np.sqrt(np.mean(f * f))) if len(f) else 0.0
        speech = rms >= self.threshold
        if not self.started:
            if not speech:
                return None
            self.started = True
            self.silent = 0
            self.buf = [chunk_i16.copy()]
        else:
            self.buf.append(chunk_i16.copy())
            self.silent = 0 if speech else self.silent + 1
        if self.started and (self.silent >= self.silence_chunks or len(self.buf) >= self.max_chunks):
            audio = np.concatenate(self.buf).astype(np.float32) / 32768.0
            self.reset()
            if len(audio) >= int(SAMPLE_RATE * 0.15):
                return audio
        return None


# --- push-to-talk ----------------------------------------------------
# SIGUSR1 dispara a escuta como se a wake word tivesse sido detectada
# O CLI `jarvis talk` deixa um pedido consumido quando o serviço está pronto.
PTT = threading.Event()


def take_talk_request() -> bool:
    """Consome a chamada do atalho, inclusive se chegou antes do serviço iniciar."""
    try:
        TALK_REQUEST_FILE.unlink()
        return True
    except FileNotFoundError:
        return False


def _on_sigusr1(signum, frame):
    PTT.set()


# --- main loop -------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true", help="dry-run (nao abre layouts nem suspende)")
    ap.add_argument("--whisper-model", default=None, help="sobrescreve whisper_model do config")
    ap.add_argument("--stt", default=None, choices=["auto", "local", "nemotron", "openai"], help="sobrescreve stt_provider")
    ap.add_argument("--wake-threshold", type=float, default=WAKE_THRESHOLD)
    args = ap.parse_args()
    if args.whisper_model:
        CFG["whisper_model"] = args.whisper_model
    if args.stt:
        CFG["stt_provider"] = args.stt

    print(f">> config: {jarvis_config.CONFIG_FILE} "
          f"({'existe' if jarvis_config.CONFIG_FILE.exists() else 'ausente — defaults'})")
    print(f">> idioma: {LANG} | voz: {VOICE_NAME}")
    print('>> carregando wake word (ehi er0s / ehi_er0s)...')
    wake = WakeModel(wakeword_models=[WAKE_WORD], inference_framework="onnx")
    phrase_wake = PhraseWake()

    print(">> carregando reconhecimento de fala...")
    stt = jarvis_stt.build_transcriber(CFG, terms=stt_terms(), language=jarvis_i18n.STT_LANG[LANG])
    print(f">> reconhecimento: {stt.label}")

    print(">> carregando VAD (silero / faster-whisper)...")
    vad_model = get_vad_model()

    projs = list_projects()
    print(f">> projetos ({len(projs)}): {', '.join(projs)}")
    print(">> script de layout:", LAYOUT_SCRIPT, "(existe)" if LAYOUT_SCRIPT.exists() else "(AUSENTE!)")
    print(">> viewer da janela:", VIEWER_SCRIPT, "(existe)" if VIEWER_SCRIPT.exists() else "(AUSENTE!)")
    print(">> voz:", ("kokoro " + KOKORO_VOICE) if KOKORO else VOICE)
    print(f">> roteamento: {CFG['routing_mode']} | agente: {model_label()}")
    print(f">> modo: {'TEST (dry-run)' if args.test else 'REAL'}")
    signal.signal(signal.SIGUSR1, _on_sigusr1)
    signal.signal(signal.SIGUSR2, _on_sigusr2)
    picoh_daemon = jarvis_picoh.spawn_daemon(PICOH_PORT) if PICOH_ENABLED else None
    print(f">> picoh: {'daemon iniciado (procura o robô nas portas USB)' if picoh_daemon else 'off'}")
    jarvis_dictate.set_recording(False)
    jarvis_dictate.POLISHING_FILE.unlink(missing_ok=True)
    jarvis_dictate.SKIP_POLISH_FILE.unlink(missing_ok=True)
    jarvis_consent.revoke_grants()   # nenhum "permitir o resto" sobrevive a um restart
    jarvis_consent.cancel_all()
    sweep_model_tmp()
    if SYSTEM_ACCESS != "full":
        for prov in ("claude", "codex"):
            if shutil.which(prov) and not cli_supports_safe_mode(prov):
                print(f">> AVISO: {prov} instalado não tem as flags do modo seguro — acesso à máquina indisponível por ele")
    # sincroniza o modo de escuta com a config (o `jarvis wake` alterna o marcador em runtime)
    if CFG["wake_word_enabled"]:
        WAKE_OFF_FILE.unlink(missing_ok=True)
    else:
        WAKE_OFF_FILE.touch()
    spoken = 'ehi er0s'
    print(f">> pronto — diga '{spoken}' (o atalho Ctrl+Shift+J) e fale depois da saudação\n")

    def microphone_device():
        forced = (os.environ.get("EROS_MICROPHONE") or CFG.get("microphone") or "").strip()
        if forced:
            return forced
        try:
            src = subprocess.run(["pactl", "get-default-source"], capture_output=True, text=True, timeout=3).stdout.strip()
            if src and not src.endswith(".monitor"):
                listing = subprocess.run(["pactl", "list", "sources"], capture_output=True, text=True, timeout=3).stdout
                for block in listing.split("Source #"):
                    if ("Name: " + src) in block:
                        for line in block.splitlines():
                            if line.strip().startswith("Description:"):
                                desc = line.split("Description:", 1)[1].strip()
                                if desc:
                                    return desc
        except Exception:
            pass
        for dev in sd.query_devices():
            name = str(dev.get("name", "")).lower()
            if dev.get("max_input_channels", 0) > 0 and not any(
                word in name for word in ("monitor", "loopback", "kepler", "firefox", "gameaudio",
                                          "speech-dispatcher", "hdmi", "default", "pulse", "pipewire", "jack", "alsa capture")
            ):
                return dev.get("name")
        return None

    mic_device = microphone_device()
    print(f">> microfono: {mic_device or 'default'}")

    def open_stream() -> sd.InputStream:
        kwargs = {"samplerate": SAMPLE_RATE, "channels": 1, "dtype": "int16", "blocksize": CHUNK}
        if mic_device:
            kwargs["device"] = mic_device
        st = sd.InputStream(**kwargs)
        st.start()
        return st

    stream = open_stream()

    # chime inicial confirmando que tá no ar
    chime(660, 990, ms=80, vol=0.15)

    try:
        wake_was_off = False
        while True:
            if take_talk_request():
                PTT.set()
            if not (PTT.is_set() or DICT.is_set()) and speak_late_answers() and stream is not None:
                wake.reset()
                flush_stream(stream)
            # Modo manual (marcador jarvis-wake-off): sem escuta da wake word — o
            # mic fica FECHADO enquanto ocioso; só o push-to-talk (SIGUSR1) e o
            # ditado (SIGUSR2) abrem o stream, que volta a fechar em seguida.
            wake_off = WAKE_OFF_FILE.exists()
            if wake_off != wake_was_off:
                wake_was_off = wake_off
                print("[wake] escuta da wake word DESLIGADA — mic fechado; push-to-talk e ditado seguem ativos"
                      if wake_off else "[wake] escuta da wake word religada")
            score = 0.0
            heard_rest = None
            try:
                if wake_off:
                    # fecha o stream de verdade: o node de captura some do
                    # PipeWire (nenhum indicador de mic em uso enquanto ocioso)
                    if stream is not None:
                        stream.stop()
                        stream.close()
                        stream = None
                    if not (PTT.is_set() or DICT.is_set()):
                        time.sleep(0.12)
                        continue
                    stream = open_stream()
                else:
                    if stream is None:
                        stream = open_stream()
                        wake.reset()
                    data, _ = stream.read(CHUNK)
                    chunk = data.flatten()
                    pred = wake.predict(chunk)
                    score = max(pred.values()) if pred else 0.0
                    if score <= args.wake_threshold and not (PTT.is_set() or DICT.is_set()):
                        phrase = phrase_wake.feed(chunk)
                        if phrase is not None:
                            try:
                                heard_text = stt.transcribe(phrase)
                                rest = match_wake_phrase(heard_text)
                                if rest is not None:
                                    print(f"[wake] ehi er0s detectado (frase: {_txt(heard_text)})")
                                    heard_rest = rest
                            except Exception as e:
                                print(f"[wake] frase erro: {e}")
            except Exception as e:
                print(f"[loop erro na leitura/wake: {e}] — sleep 1s e tenta de novo")
                time.sleep(1)
                continue

            if DICT.is_set():
                DICT.clear()
                cmd = jarvis_dictate.take_command()
                if cmd in ("start", "toggle"):
                    try:
                        run_dictation(stream, stt, args, duck=(cmd == "toggle"), vad_model=vad_model)
                    except Exception as e:
                        print(f"[dict erro: {type(e).__name__}: {e}]")
                        jarvis_dictate.set_recording(False)
                    try:
                        wake.reset()
                        flush_stream(stream)
                    except Exception:
                        pass
                continue

            ptt = PTT.is_set()
            if ptt:
                PTT.clear()
            if ptt or heard_rest is not None:
                try:
                    phrase_wake.reset()
                    if ptt:
                        print("[wake] push-to-talk (atalho)")
                    elif heard_rest is not None:
                        print("[wake] ehi er0s (frase italiana)")
                    else:
                        print(f"[wake] wake word detectada (score={score:.2f})")
                    run_conversation(stream, wake, stt, vad_model, args, initial_text=heard_rest or "")

                except Exception as e:
                    print(f"[wake handler erro: {type(e).__name__}: {e}]")
                    try:
                        tts(T(LANG, "problem"))
                    except Exception:
                        pass

                # reset wake word state + cooldown (sempre roda, mesmo após erro)
                try:
                    wake.reset()
                    time.sleep(0.3)
                    flush_stream(stream)
                except Exception:
                    pass
                print("-> aguardando novo wake word...\n")

    except KeyboardInterrupt:
        print("\n>> bye")
    finally:
        claude_executor.shutdown(wait=False, cancel_futures=True)
        if picoh_daemon is not None:
            picoh_daemon.terminate()
        try:
            if stream is not None:
                stream.stop()
                stream.close()
        except Exception:
            pass


if __name__ == "__main__":
    main()
