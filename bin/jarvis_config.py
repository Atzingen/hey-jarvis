#!/usr/bin/python3
"""Configuração do Er0s: schema, defaults, load/save e perfis.

Arquivo do usuário: ~/.config/jarvis/config.toml (só as chaves alteradas).
Perfis salvos:      ~/.config/jarvis/profiles/<nome>.toml
Defaults:           SETTINGS abaixo (o comportamento "de fábrica").

Uso como CLI (chamado por `hey-er0s config ...`):
    jarvis_config.py show            # todas as chaves, valor atual e default
    jarvis_config.py get <chave>
    jarvis_config.py set <chave> <valor>
    jarvis_config.py reset [<chave>] # volta ao default (tudo, ou só a chave)
    jarvis_config.py path            # caminho do config.toml
"""

from __future__ import annotations

import os
import tempfile
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jarvis_i18n  # noqa: E402

CONFIG_DIR = Path.home() / ".config/jarvis"
CONFIG_FILE = CONFIG_DIR / "config.toml"
PROFILES_DIR = CONFIG_DIR / "profiles"
VOICES_DIR = Path.home() / ".local/share/piper-voices"

WAKE_WORDS = ["hey_jarvis", "alexa", "hey_mycroft", "hey_rhasspy"]
CLAUDE_MODELS = ["fable", "opus", "sonnet", "haiku"]
EFFORTS = ["low", "medium", "high"]
SYSTEM_ACCESS_MODES = ["ask", "full", "off"]
# system_access era booleano até a 2.1. `true` (acesso total, --dangerously-*)
# vira `ask`: o modo sem confirmação exige opt-in explícito nesta versão.
LEGACY_SYSTEM_ACCESS = {True: "ask", False: "off", "true": "ask", "false": "off"}

def available_voices() -> list[str]:
    return ["auto"] + sorted(p.stem for p in VOICES_DIR.glob("*.onnx"))


@dataclass
class Setting:
    key: str
    default: object
    label: str
    help: str
    section: str = "main"            # "main" | "advanced"
    group: str = ""                  # subtítulo dentro da seção
    choices: list | None = None      # enum -> cicla com Enter/setas
    min: float | None = None
    max: float | None = None
    step: float | None = None        # incremento das setas em números
    multiline: bool = False          # texto longo: edita no $EDITOR
    secret: bool = False             # mascarado no show/UI; arquivo fica 0600
    free_choices: bool = False       # choices só sugerem (UI cicla), qualquer valor é aceito

    @property
    def type(self) -> type:
        return type(self.default)


def mask(value: str) -> str:
    value = str(value)
    if not value:
        return ""
    return value[:4] + "…" + value[-4:] if len(value) > 12 else "•" * len(value)


SETTINGS: list[Setting] = [
    # --- principais -------------------------------------------------
    Setting("language", "it", "Idioma",
            "Idioma em que o Er0s fala e entende. Define também a voz padrão e o idioma do reconhecimento.",
            group="Geral", choices=jarvis_i18n.LANGUAGES),
    Setting("wake_word_enabled", True, "Escuta da palavra-chave",
            "on = fica escutando \"ehi er0s\"; off = mic fechado quando ocioso — só o "
            "push-to-talk (Ctrl+Shift+H) e o ditado (Ctrl+Shift+K/L) ativam. `jarvis wake` alterna na hora.",
            group="Escuta"),
    Setting("wake_word", "hey_jarvis", "Palavra-chave",
            "Modelo openWakeWord que acorda o assistente.",
            group="Escuta", choices=WAKE_WORDS),
    Setting("wake_threshold", 0.5, "Sensibilidade da palavra-chave",
            "Score mínimo pra disparar (menor = mais sensível, mais falso-positivo).",
            group="Escuta", min=0.2, max=0.95, step=0.05),
    Setting("stt_provider", "auto", "Reconhecimento de fala",
            "nemotron = streaming local (instale com jarvis stt install-nemotron); "
            "openai = streaming por API com chave; local = Whisper. "
            "auto mantém a seleção antiga: GPU→Whisper; sem GPU→API se houver chave, senão Whisper CPU.",
            group="Escuta", choices=["auto", "local", "nemotron", "openai"]),
    Setting("stt_vocabulary_enabled", True, "Usar vocabulário no reconhecimento",
            "Favorece nomes e termos técnicos durante a transcrição. Desative para comparar sem pistas.",
            group="Escuta"),
    Setting("stt_vocabulary", "", "Vocabulário pessoal",
            "Uma palavra ou expressão por linha (ou separadas por vírgula), até 100 entradas. "
            "Substitui a lista automática; vazio usa os nomes básicos e dos projetos. "
            "Whisper aproveita até 223 tokens. Na opção OpenAI, as palavras são enviadas à API.",
            group="Escuta", multiline=True),
    Setting("openai_api_key", "", "Chave da OpenAI (API)",
            "Usada pelo reconhecimento openai. Vazio = variável de ambiente OPENAI_API_KEY.",
            group="Escuta", secret=True),
    Setting("end_silence_seconds", 1.2, "Silêncio que encerra a fala (s)",
            "Pausa contínua que marca o fim do que você disse. Suba se ele te corta.",
            group="Escuta", min=0.5, max=4.0, step=0.1),
    Setting("followup_seconds", 20.0, "Janela de follow-up (s)",
            "Tempo ouvindo sem wake word depois de cada resposta.",
            group="Escuta", min=5.0, max=90.0, step=5.0),

    Setting("routing_mode", "agent", "Modo de atendimento",
            "agent = assinatura, sem roteador; assistant = modelo inicial por API; jev = Jev; "
            "local = classificador opcional na CPU. Sem configuração válida, usa a assinatura.",
            group="Roteamento", choices=["agent", "assistant", "jev", "local"]),
    Setting("api_provider", "none", "Respostas por API (opcional)",
            "none mantém respostas por assinatura. openai habilita chamadas pagas separadas; "
            "ter chave de transcrição não ativa esta opção.", group="Roteamento", choices=["none", "openai"]),
    Setting("api_model", "", "Modelo da API",
            "Identificador do modelo autorizado para respostas por API; vazio desativa essa rota.", group="Roteamento"),
    Setting("api_effort", "low", "Esforço da API",
            "Esforço suportado pelo modelo escolhido. Vazio omite o parâmetro.",
            group="Roteamento", choices=["", "none", "minimal", "low", "medium", "high", "xhigh"]),
    Setting("api_web_search", True, "Busca web pela API",
            "Permite busca web na API de respostas habilitada. Precisa de suporte do modelo; "
            "pode consumir créditos adicionais.", group="Roteamento"),
    Setting("jev_api_key", "", "Chave do Jev",
            "Usada somente no modo jev. Vazio usa JEV_API_KEY; sem chave, usa a assinatura.",
            group="Roteamento", secret=True),
    Setting("agent_strong_model", "", "Modelo do agente (tarefa complexa)",
            "Opcional, do mesmo provedor do agente. Vazio mantém o modelo atual.", group="Roteamento"),
    Setting("agent_strong_effort", "", "Esforço do agente (tarefa complexa)",
            "Vazio mantém o esforço atual. Usado pelo roteador se o modelo forte estiver configurado.",
            group="Roteamento", choices=["", "low", "medium", "high", "xhigh", "max"]),
    Setting("api_strong_model", "", "Modelo da API (tarefa complexa)",
            "Opcional; vazio impede escalar para outra API.", section="advanced", group="Roteamento"),
    Setting("api_strong_effort", "high", "Esforço da API (tarefa complexa)",
            "Precisa ser suportado pelo modelo configurado; vazio omite o parâmetro.",
            section="advanced", group="Roteamento", choices=["", "none", "minimal", "low", "medium", "high", "xhigh"]),
    Setting("router_timeout_seconds", 5.0, "Limite da classificação (s)",
            "Prazo do Jev ou classificador local; ultrapassado, usa o agente.",
            section="advanced", group="Roteamento", min=0.2, max=30.0, step=0.5),
    Setting("api_timeout_seconds", 30.0, "Limite da resposta por API (s)",
            "Prazo por chamada. Uma execução de estado incerto não é reenviada automaticamente.",
            section="advanced", group="Roteamento", min=1.0, max=300.0, step=1.0),
    Setting("local_router_idle_seconds", 300, "Classificador: descarregar após (s)",
            "Libera a memória do classificador local após inatividade.",
            section="advanced", group="Roteamento", min=10, max=3600, step=10),
    Setting("agent_session_mode", "auto", "Sessões do agente",
            "auto usa sessão nativa quando todas as capacidades estiverem disponíveis; "
            "legacy mantém o executor de compatibilidade.",
            group="Roteamento", choices=["auto", "legacy"]),
    Setting("agent_session_max_hours", 12, "Sessões do agente — vida máxima (h)",
            "Uma sessão nativa mais velha que isso é encerrada e a próxima conversa abre outra. "
            "A sessão também é trocada quando o prompt de sistema ou o arquivo de contexto mudam.",
            section="advanced", group="Roteamento", min=1, max=168, step=1),
    Setting("quick_provider", "opencode", "Agente por assinatura",
            "codex = OpenAI Codex CLI; claude = Claude Code CLI; opencode = OpenCode CLI (agente locale).",
            group="Modelos", choices=["opencode", "claude", "codex"]),
    Setting("opencode_model", "openvidia/nvidia/nemotron-3.5-super-vl-120b-a12b", "Modello OpenCode",
            "provider/modello per OpenCode CLI; vuoto usa il default di OpenCode.",
            group="Modelos", free_choices=True),
    Setting("opencode_fallback_model", "openvidia/qwen/qwen4-35b-a3b", "Modello OpenCode di riserva",
            "usato se il modello principale OpenCode non risponde.",
            group="Modelos", free_choices=True),
    Setting("opencode_session", "ses_hey_er0s", "Sessione OpenCode",
            "id della sessione persistente usata da hey-er0s.",
            group="Modelos"),
    Setting("system_access", "ask", "Acesso ao computador",
            "ask = o modelo não tem shell nem acesso a arquivos: cada comando que ele quiser "
            "rodar (até ler um arquivo) aparece numa janela pra você autorizar; full = sem "
            "sandbox e sem confirmação (--dangerously-*), só se você confia no que fala perto "
            "do mic; off = só responde de conhecimento.",
            group="Modelos", choices=SYSTEM_ACCESS_MODES),
    Setting("codex_model", "", "Modelo do Codex",
            "Vazio usa o default do Codex CLI. Só vale com provedor codex; ←/→ percorre os "
            "modelos conhecidos, Enter aceita qualquer nome.",
            group="Modelos", free_choices=True,
            choices=["", "gpt-6-astra", "gpt-6-sol", "gpt-6-luna", "gpt-5.6-sol", "gpt-5.6-terra",
                     "gpt-5.6-luna", "gpt-5.5", "gpt-5.4"]),
    Setting("codex_effort", "low", "Esforço do Codex",
            "model_reasoning_effort do Codex nas perguntas rápidas.",
            group="Modelos", choices=EFFORTS),
    Setting("codex_fast", True, "Codex em modo rápido (fast)",
            "service_tier=fast: processamento prioritário, respostas mais rápidas "
            "(consome mais do plano). Desligado usa o tier padrão.",
            group="Modelos"),
    Setting("claude_fast", False, "Claude em modo rápido (fast)",
            "fastMode do Claude Code: respostas mais rápidas no modelo que suporta, com preço "
            "por token maior. Desligado usa o modo normal.",
            group="Modelos"),
    Setting("claude_quick_model", "sonnet", "Claude — modelo rápido",
            "Usado nas perguntas rápidas quando o provedor é claude.",
            group="Modelos", choices=CLAUDE_MODELS),
    Setting("claude_quick_effort", "low", "Claude — esforço rápido",
            "Esforço de raciocínio nas perguntas rápidas via claude.",
            group="Modelos", choices=EFFORTS),
    Setting("deep_model", "fable", "\"Pense bem\" — modelo",
            "Sempre via Claude Code CLI. fable = Claude Fable 5 (mais capaz).",
            group="Modelos", choices=CLAUDE_MODELS),
    Setting("deep_effort", "high", "\"Pense bem\" — esforço",
            "Esforço de raciocínio do pense bem.",
            group="Modelos", choices=EFFORTS),

    Setting("microphone", "", "Microfone",
            "Nome o indice del dispositivo di ingresso; vuoto = solo microfono di sistema, mai monitor di app.",
            group="Voz"),
    Setting("voice", "auto", "Voz (Piper)",
            "auto escolhe a voz do idioma; arquivos .onnx em ~/.local/share/piper-voices.",
            group="Voz", choices=available_voices(), free_choices=True),
    Setting("voice_length_scale", 1.15, "Velocidade da voz",
            ">1 mais lento e formal; <1 mais rápido.",
            group="Voz", min=0.7, max=1.8, step=0.05),
    Setting("greeting", "", "Saudação",
            "Frase falada quando a palavra-chave dispara. Vazio = padrão do idioma.",
            group="Voz"),
    Setting("address", "", "Tratamento",
            "Como o Er0s se dirige a você nas falas fixas e no prompt (senhor, chefe, um nome...). "
            "Vazio = \"senhor\" / \"sir\" pelo idioma. O modelo é instruído a nunca usar seu nome por conta própria.",
            group="Voz"),

    Setting("window_enabled", True, "Janela da conversa",
            "Janela flutuante com fase, countdown, trocas e dicas.",
            group="Interface"),
    Setting("window_style", "auto", "Estilo da janela",
            "auto = gráfica (quickshell no Omarchy; senão PySide6) com o avatar do Er0s e o anel "
            "que pulsa com a voz, ou terminal onde não há Qt; graphic = só gráfica; terminal = a "
            "janela de texto (alacritty).",
            group="Interface", choices=["auto", "graphic", "terminal"]),
    Setting("picoh", "auto", "Robô Picoh",
            "auto = se um Picoh (robô da Ohbot) estiver no USB ele vira o rosto do Er0s: cor da "
            "base por fase, boca no ritmo da voz, olhos; off = não procura o robô.",
            group="Interface", choices=["auto", "off"]),

    Setting("dictation_window", True, "Janela do ditado",
            "Mostra a transcrição ao vivo e o medidor de áudio enquanto você dita.",
            group="Ditado"),
    Setting("dictation_output", "paste", "Saída do ditado",
            "paste = copia e cola na janela ativa (Ctrl+V; Ctrl+Shift+V em terminais); "
            "type = digita o texto; clipboard = só copia (fica no topo do histórico).",
            group="Ditado", choices=["paste", "type", "clipboard"]),
    Setting("dictation_live", False, "Escrever durante o ditado",
            "Mostra palavras provisórias na janela e digita trechos confirmados nas pausas. "
            "Não revisa com IA nem cola tudo de novo ao terminar. Se trocar de janela, "
            "interrompe a escrita e mantém o texto completo no clipboard. Saída clipboard só copia ao final.",
            group="Ditado"),
    Setting("dictation_duck", 0.5, "Abaixar a música ao ditar (fator)",
            "Multiplica o volume do som enquanto o ditado por toggle grava e restaura ao parar "
            "(0.5 = cai pela metade; 1 = não mexe). Só no atalho de toggle, não no push-to-talk.",
            group="Ditado", min=0.0, max=1.0, step=0.05),
    Setting("dictation_polish", False, "Revisar texto com IA após ditar",
            "Desligado: entrega o texto bruto. Ligado: revisa com Ollama local; "
            "Esc durante a revisão interrompe e entrega o texto bruto, já disponível no clipboard.",
            group="Ditado"),
    Setting("dictation_polish_model", "gemma3:4b", "Modelo da revisão",
            "Modelo do Ollama usado na revisão do ditado.",
            group="Ditado"),

    Setting("narration", "auto", "Narrar o progresso enquanto pensa",
            "A cada N segundos o Er0s fala o que o modelo está fazendo. auto = detecta "
            "(Ollama+GPU → local; senão chave OpenAI → openai; senão templates); local = Ollama; "
            "openai = API; self = o próprio modelo narra; templates = frases fixas; off = mudo.",
            group="Narração", choices=["auto", "local", "openai", "self", "templates", "off"]),

    # --- avançado ---------------------------------------------------
    Setting("whisper_model", "auto", "Modelo Whisper (local)",
            "auto = large-v3-turbo em GPU, small em CPU. Maior = mais preciso e mais lento.",
            section="advanced", group="Reconhecimento",
            choices=["auto", "tiny", "base", "small", "medium", "large-v3-turbo", "large-v3"]),
    Setting("whisper_device", "auto", "Dispositivo do Whisper",
            "auto detecta CUDA; force cpu se a GPU estiver ocupada.",
            section="advanced", group="Reconhecimento", choices=["auto", "cuda", "cpu"]),
    Setting("nemotron_device", "auto", "Dispositivo do Nemotron",
            "auto escolhe o acelerador do runtime instalado; cpu funciona sem GPU; "
            "cuda usa NVIDIA; metal usa Apple Silicon. Falhas voltam ao Whisper.",
            section="advanced", group="Reconhecimento", choices=["auto", "cpu", "cuda", "metal"]),
    Setting("nemotron_vocabulary_boost", 0.5, "Força do vocabulário no Nemotron",
            "0 desliga as pistas no Nemotron; comece com 0.5. Valores altos podem inserir palavras indevidas. "
            "Instalações antigas precisam atualizar o modelo com jarvis stt install-nemotron.",
            section="advanced", group="Reconhecimento", min=0.0, max=5.0, step=0.25),
    Setting("openai_stt_model", "gpt-live-transcribe", "Modelo OpenAI (tempo real)",
            "gpt-live-transcribe = streaming com deltas (recomendado); gpt-realtime-whisper = alternativa.",
            section="advanced", group="Reconhecimento",
            choices=["gpt-live-transcribe", "gpt-realtime-whisper", "gpt-4o-transcribe", "gpt-4o-mini-transcribe"]),
    Setting("vad_speech_threshold", 0.5, "Limiar do VAD",
            "Probabilidade mínima do silero pra considerar fala.",
            section="advanced", group="Reconhecimento", min=0.2, max=0.9, step=0.05),
    Setting("first_speech_wait_seconds", 6.0, "Espera pela 1ª fala (s)",
            "Quanto tempo esperar você começar a falar após a saudação.",
            section="advanced", group="Reconhecimento", min=2.0, max=20.0, step=1.0),
    Setting("max_utterance_seconds", 45.0, "Duração máxima da fala (s)",
            "Teto duro por fala.",
            section="advanced", group="Reconhecimento", min=10.0, max=180.0, step=5.0),
    Setting("preroll_chunks", 6, "Pré-roll (chunks de 80 ms)",
            "Áudio guardado antes do início da fala pra não cortar a 1ª sílaba.",
            section="advanced", group="Reconhecimento", min=0, max=20, step=1),

    Setting("max_history_exchanges", 4, "Trocas enviadas como contexto",
            "Quantas perguntas/respostas anteriores vão junto pro modelo.",
            section="advanced", group="Conversa", min=0, max=12, step=1),
    Setting("handoff_seconds_quick", 45, "Prazo da pergunta rápida (s)",
            "Depois disso o trabalho vai pra um terminal separado (não é morto).",
            section="advanced", group="Conversa", min=10, max=600, step=5),
    Setting("handoff_seconds_deep", 180, "Prazo do pense bem (s)",
            "Idem, para o pense bem.",
            section="advanced", group="Conversa", min=30, max=1800, step=30),
    Setting("handoff_max_minutes", 30, "Duração máxima do turno (min)",
            "Um trabalho que foi pro terminal rascunho é encerrado (scope inteiro) depois disso.",
            section="advanced", group="Conversa", min=1, max=240, step=1),
    Setting("narration_interval_quick", 8, "Narração — intervalo rápida (s)",
            "Segundos de silêncio antes de narrar, na pergunta rápida.",
            section="advanced", group="Narração", min=3, max=60, step=1),
    Setting("narration_interval_deep", 15, "Narração — intervalo pense bem (s)",
            "Idem, para o pense bem.",
            section="advanced", group="Narração", min=3, max=60, step=1),
    Setting("narration_first_seconds", 3.0, "Narração — primeira frase (s)",
            "Espera mínima até a primeira frase de progresso, que sai assim que o modelo começa "
            "a agir (roda um comando, lê algo). As seguintes respeitam o intervalo normal.",
            section="advanced", group="Narração", min=1.0, max=30.0, step=0.5),
    Setting("narration_local_model", "gemma3:4b", "Narração — modelo local (Ollama)",
            "Modelo do Ollama que gera a frase de progresso.",
            section="advanced", group="Narração"),
    Setting("narration_openai_model", "gpt-5.4-nano", "Narração — modelo OpenAI",
            "Modelo da Responses API usado quando a narração roda pela OpenAI (chave openai_api_key).",
            section="advanced", group="Narração",
            choices=["gpt-5.4-nano", "gpt-5.4-mini", "gpt-5.6-luna"], free_choices=True),
    Setting("context_file", "~/.config/jarvis/contexto.md", "Arquivo de contexto pessoal",
            "Texto anexado ao prompt de sistema quando o modelo tem acesso ao computador: onde "
            "ficam seus dados, que ferramentas consultar. Arquivo ausente não muda nada.",
            section="advanced", group="Conversa"),
    Setting("system_prompt", "", "Prompt de sistema",
            "Instruções de estilo enviadas ao modelo (edite no $EDITOR). Vazio = padrão do idioma.",
            section="advanced", group="Conversa", multiline=True),

    Setting("barge_min_rms", 0.012, "Barge-in — piso de energia (RMS)",
            "Sua fala precisa passar disso pra interromper. Ambiente típico ≈ 0.005.",
            section="advanced", group="Interrupção (barge-in)", min=0.002, max=0.1, step=0.002),
    Setting("tts_bleed_factor", 1.5, "Barge-in — fator sobre o vazamento",
            "Fala precisa superar N× o nível do TTS captado pelo mic.",
            section="advanced", group="Interrupção (barge-in)", min=1.0, max=4.0, step=0.1),
    Setting("barge_tts_warmup_frames", 4, "Barge-in — frames de calibração",
            "Frames de 160 ms medindo o vazamento antes de permitir interromper.",
            section="advanced", group="Interrupção (barge-in)", min=1, max=12, step=1),
    Setting("barge_hits_tts", "3/4", "Barge-in durante a fala (N/M)",
            "Dispara com N dos últimos M frames com fala, enquanto o Er0s fala.",
            section="advanced", group="Interrupção (barge-in)",
            choices=["2/3", "3/4", "4/5", "4/6"]),
    Setting("barge_hits_idle", "2/3", "Barge-in pensando (N/M)",
            "Idem, enquanto o Er0s só pensa (sem TTS).",
            section="advanced", group="Interrupção (barge-in)",
            choices=["1/2", "2/3", "3/4"]),
    Setting("interrupt_threshold_boost", 0.2, "Wake word durante resposta (+)",
            "Somado à sensibilidade pra reduzir falso-positivo do próprio TTS.",
            section="advanced", group="Interrupção (barge-in)", min=0.0, max=0.5, step=0.05),
    Setting("barge_debug", True, "Log de calibração do barge-in",
            "Escreve níveis rms/gate/vad no journal a cada segundo na fase busy.",
            section="advanced", group="Interrupção (barge-in)"),
    Setting("log_transcripts", False, "Transcrições no log",
            "Escreve o texto do que você falou, ditou e da resposta no journal (jarvis log). "
            "Desligado, o log traz só tamanhos e tempos.",
            section="advanced", group="Interrupção (barge-in)"),

    Setting("dictation_max_seconds", 600, "Duração máxima do ditado (s)",
            "Teto de gravação de um ditado sem a tecla de parar.",
            section="advanced", group="Sistema", min=30, max=3600, step=30),
    Setting("dev_dir", "~/Desktop/dev", "Pasta dos projetos",
            "Onde \"abrir <projeto>\" procura.",
            section="advanced", group="Sistema"),
    Setting("picoh_port", "", "Porta serial do Picoh",
            "Vazio = procura em todas as portas seriais USB pelo handshake. Fixe (ex.: /dev/ttyACM0) "
            "se houver outras placas seriais que não devem ser sondadas.",
            section="advanced", group="Sistema"),
    Setting("layout_script", "~/.local/bin/dev-layout", "Script de layout",
            "Executado como <script> <projeto>.",
            section="advanced", group="Sistema"),
]

LEGACY_KEYS = {"deep_model", "deep_effort", "handoff_seconds_deep", "narration_interval_deep"}
for _setting in SETTINGS:
    if _setting.key in LEGACY_KEYS:
        _setting.section = "legacy"
        _setting.label = "Configuração legada: " + _setting.key
        _setting.help = "Preservada para reversão; não controla o roteamento atual."

BY_KEY = {s.key: s for s in SETTINGS}

GROUP_EN = {"Roteamento": "Routing", "Geral": "General", "Escuta": "Listening", "Modelos": "Models", "Voz": "Voice",
            "Interface": "Interface", "Reconhecimento": "Recognition", "Conversa": "Conversation",
            "Interrupção (barge-in)": "Interruption (barge-in)", "Sistema": "System", "Ditado": "Dictation",
            "Narração": "Narration"}


def text_for(setting: Setting, lang: str) -> tuple[str, str]:
    """(rótulo, ajuda) no idioma da configuração."""
    if jarvis_i18n.norm_lang(lang) == "en":
        return jarvis_i18n.SETTING_TEXT_EN.get(setting.key, (setting.label, setting.help))
    return setting.label, setting.help


def group_for(group: str, lang: str) -> str:
    return GROUP_EN.get(group, group) if jarvis_i18n.norm_lang(lang) == "en" else group


def defaults() -> dict:
    return {s.key: s.default for s in SETTINGS}


def _coerce(setting: Setting, value):
    """Converte valor vindo de TOML/CLI pro tipo do default; ValueError se inválido."""
    t = setting.type
    if setting.key == "system_access":
        key = value if isinstance(value, bool) else str(value).strip().lower()
        value = LEGACY_SYSTEM_ACCESS.get(key, value)
    if t is bool:
        if isinstance(value, bool):
            return value
        v = str(value).strip().lower()
        if v in ("1", "true", "yes", "on", "sim"):
            return True
        if v in ("0", "false", "no", "off", "nao", "não"):
            return False
        raise ValueError(f"{setting.key}: esperado true/false, veio {value!r}")
    if t is int:
        out = int(float(value))
    elif t is float:
        out = float(value)
    else:
        out = str(value)
    if setting.choices is not None and not setting.free_choices and out not in setting.choices:
        raise ValueError(f"{setting.key}: {out!r} não está em {setting.choices}")
    if setting.min is not None and out < setting.min:
        raise ValueError(f"{setting.key}: {out} < mínimo {setting.min}")
    if setting.max is not None and out > setting.max:
        raise ValueError(f"{setting.key}: {out} > máximo {setting.max}")
    return out


def _read_toml(path: Path) -> dict:
    try:
        data = tomllib.loads(path.read_text())
    except FileNotFoundError:
        return {}
    except (OSError, tomllib.TOMLDecodeError) as e:
        print(f"[config] ignorando {path}: {e}", file=sys.stderr)
        return {}
    out = {}
    for key, value in data.items():
        setting = BY_KEY.get(key)
        if setting is None:
            print(f"[config] chave desconhecida ignorada: {key}", file=sys.stderr)
            continue
        try:
            out[key] = _coerce(setting, value)
        except ValueError as e:
            print(f"[config] valor inválido ignorado — {e}", file=sys.stderr)
    return out


def user_context(cfg: dict) -> str:
    """Conteúdo do arquivo de contexto pessoal (opção context_file), ou vazio se não houver."""
    path = Path(str(cfg.get("context_file", "")).strip() or "/nonexistent").expanduser()
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def load(path: Path = CONFIG_FILE) -> dict:
    """Defaults sobrescritos pelo que estiver no arquivo do usuário."""
    cfg = defaults()
    cfg.update(_read_toml(path))
    return cfg


def _toml_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    s = str(value)
    if "\n" in s or ('"' in s and "'" not in s):
        return "'''" + s.replace("'''", "''\\'") + "'''"
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def dump_toml(cfg: dict, only_changed: bool = True) -> str:
    """Serializa com comentários (label + help); por default só chaves != default."""
    lines = ["# Er0s — configuração do usuário. Chaves ausentes usam o default.",
             "# Edite pela UI (`hey-er0s config`) ou à mão; `hey-er0s config show` lista tudo.", ""]
    current_group = None
    for s in SETTINGS:
        value = cfg.get(s.key, s.default)
        if only_changed and value == s.default:
            continue
        header = f"{'Avançado — ' if s.section == 'advanced' else ''}{s.group}"
        if header != current_group:
            lines.append(f"# ── {header}")
            current_group = header
        lines.append(f"# {s.label}: {s.help}")
        if s.choices:
            lines.append(f"#   opções: {', '.join(map(str, s.choices))}")
        if not only_changed or value != s.default:
            lines.append(f"# default: {_toml_value(s.default)}")
        lines.append(f"{s.key} = {_toml_value(value)}")
        lines.append("")
    return "\n".join(lines)


def write_private(path: Path, text: str) -> None:
    """Troca atômica com temporário exclusivo que já nasce 0600: config e perfis levam chaves
    de API, e dois salvamentos ao mesmo tempo não disputam o mesmo arquivo."""
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as output:
            output.write(text)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def save(cfg: dict, path: Path = CONFIG_FILE) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    write_private(path, dump_toml(cfg))


# --- perfis ------------------------------------------------------------

def list_profiles() -> list[str]:
    if not PROFILES_DIR.is_dir():
        return []
    return sorted(p.stem for p in PROFILES_DIR.glob("*.toml"))


def save_profile(name: str, cfg: dict) -> Path:
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in name.strip()) or "perfil"
    PROFILES_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(PROFILES_DIR, 0o700)
    path = PROFILES_DIR / f"{safe}.toml"
    write_private(path, dump_toml(cfg, only_changed=False))
    return path


def load_profile(name: str) -> dict:
    cfg = defaults()
    cfg.update(_read_toml(PROFILES_DIR / f"{name}.toml"))
    return cfg


# --- CLI ---------------------------------------------------------------

def _fmt(value, setting: Setting | None = None) -> str:
    if setting is not None and setting.secret:
        return repr(mask(value))
    if isinstance(value, str) and len(value) > 60:
        return repr(value[:57] + "...")
    return repr(value)


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "show"
    cfg = load()

    if cmd == "path":
        print(CONFIG_FILE)
        return 0

    if cmd == "show":
        lang = cfg["language"]
        section = None
        for s in SETTINGS:
            if s.section == "legacy":
                continue
            if s.section != section:
                section = s.section
                print(f"\n[{jarvis_i18n.T(lang, 'cfg_main' if section == 'main' else 'cfg_advanced')}]")
            mark = "*" if cfg[s.key] != s.default else " "
            print(f" {mark} {s.key:<28} = {_fmt(cfg[s.key], s):<32} (default {_fmt(s.default)})")
        print(f"\n* = alterado.  arquivo: {CONFIG_FILE}")
        return 0

    if cmd == "get" and len(argv) == 3:
        key = argv[2]
        if key not in BY_KEY:
            print(f"chave desconhecida: {key}", file=sys.stderr)
            return 2
        print(mask(cfg[key]) if BY_KEY[key].secret else cfg[key])
        return 0

    if cmd == "set" and len(argv) == 4:
        key, raw = argv[2], argv[3]
        if key not in BY_KEY:
            print(f"chave desconhecida: {key}", file=sys.stderr)
            return 2
        try:
            cfg[key] = _coerce(BY_KEY[key], raw)
        except ValueError as e:
            print(e, file=sys.stderr)
            return 2
        save(cfg)
        print(f"{key} = {_fmt(cfg[key], BY_KEY[key])}")
        return 0

    if cmd == "reset":
        if len(argv) == 3:
            key = argv[2]
            if key not in BY_KEY:
                print(f"chave desconhecida: {key}", file=sys.stderr)
                return 2
            cfg[key] = BY_KEY[key].default
            save(cfg)
            print(f"{key} = {cfg[key]!r} (default)")
        else:
            save(defaults())
            print("configuração restaurada aos defaults")
        return 0

    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
