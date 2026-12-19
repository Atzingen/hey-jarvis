#!/usr/bin/python3
"""Textos do Er0s nos dois idiomas suportados (pt-BR, en).

Tudo que o assistente FALA ou mostra ao usuário vem daqui: saudação, avisos
curtos, dicas da janela, prompt de sistema e protocolo de ações, rótulos da
tela de configuração. O idioma é a chave `language` do config.

    from jarvis_i18n import T
    T(lang, "not_heard")                 -> "Não ouvi, senhor"
    T(lang, "project_not_found", name=x) -> formatado
"""

from __future__ import annotations

LANGUAGES = ["it", "en", "pt-BR"]

# código do idioma pro reconhecimento de fala (whisper / OpenAI)
STT_LANG = {"pt-BR": "pt", "en": "en", "it": "it"}

# voz Piper padrão por idioma (arquivo em ~/.local/share/piper-voices)
DEFAULT_VOICE = {"pt-BR": "pt_BR-faber-medium", "en": "en_US-lessac-medium", "it": "kokoro:im_nicola"}

# Como o Er0s se dirige ao usuário nas falas fixas e no prompt ({address}).
# A chave `address` do config sobrescreve para todos os idiomas (set_address).
DEFAULT_ADDRESS = {"pt-BR": "senhor", "en": "sir", "it": "signore"}
_ADDRESS_OVERRIDE = ""


def set_address(text: str | None) -> None:
    """Tratamento escolhido no config (vazio = padrão do idioma)."""
    global _ADDRESS_OVERRIDE
    _ADDRESS_OVERRIDE = (text or "").strip()


def address(lang: str) -> str:
    return _ADDRESS_OVERRIDE or DEFAULT_ADDRESS.get(norm_lang(lang), "sir")


def system_prompt(lang: str, custom: str = "") -> str:
    """Prompt de sistema do idioma (ou o custom do config), com o tratamento aplicado."""
    text = custom or SYSTEM_PROMPT[norm_lang(lang)]
    return text.replace("{address}", address(lang))

STRINGS: dict[str, dict[str, str]] = {
    "pt-BR": {
        "routing_uncertain": "Não consegui confirmar o resultado. Mantive a sessão e não repeti o pedido; confira o terminal.",
        "routing_error": "Não consegui concluir este pedido. Confira o estado do Er0s antes de tentar novamente.",
        "native_handoff": "A tarefa continua na mesma sessão. Abra o terminal para acompanhar ou digitar.",
        "native_handoff_voice": "A tarefa continua no terminal, na mesma conversa.",
        "late_answer": "{address}, terminei aquele pedido que estava demorando.",
        "route_agent": "Agente · assinatura",
        "route_api": "Resposta por API",
        "route_initial_model": "Modelo inicial",
        "route_local_classifier": "Classificador local",
        "route_direct": "Direto",
        "route_selecting": "{router} · escolhendo a rota…",
        "route_same_session": "Mesma sessão",
        "route_computer": "computador",
        "route_web": "busca web",
        "route_conversation": "conversa",
        "route_key_missing": "sem chave",
        "route_api_unconfigured": "API não configurada",
        "route_web_disabled": "busca web desativada",
        "route_unavailable": "indisponível",
        "route_api_fallback": "falha ({reason}) → agente · assinatura",
        "route_native": "Sessão interativa",
        "route_legacy": "Modo de compatibilidade",
        "open_session": "Abrir terminal",
        "route_fallback": "Rota opcional indisponível; usando o agente.",
        "route_reconnecting": "Reconectando à mesma sessão, sem reenviar o pedido.",
        "route_terminal_failed": "Não consegui abrir o terminal. A sessão foi preservada.",
        "route_compatibility_notice": "CLI sem sessão nativa disponível; usando o modo de compatibilidade.",
        "route_queued": "Entrada de voz na fila; no Claude, Ctrl+B e D devolve a entrada ao Er0s.",
        "greeting": "No que vamos trabalhar, {address}?",
        "not_heard": "Não ouvi, {address}",
        "not_understood": "Não entendi, {address}",
        "thinking": "Pensando, {address}",
        "yes_sir": "Pois não, {address}?",
        "done": "Feito, {address}.",
        "problem": "Tive um problema, {address}. Pode repetir?",
        "handoff": "Está demorando mais que o normal, {address}. Deixei rodando num terminal separado.",
        "handoff_window": "(trabalho longo — seguindo em terminal separado)",
        "handoff_history": "(resposta longa entregue a um terminal separado)",
        "interrupted": "(interrompida)",
        "action_done": "(ação executada)",
        "action": "(ação)",
        "cmd_label": "comando",
        "suspend": "suspender o computador",
        "opening_project": "abrindo o projeto {name}",
        "opening_app": "abrindo {name}",
        "project_not_found": "Não achei o projeto {name}.",
        "app_not_found": "Não encontrei o aplicativo {name}.",
        "test_answer": "[test] resposta fake",
        # autorização (system_access = ask)
        "consent_needed": "Preciso da sua autorização, {address}. Veja a tela.",
        "consent_title": "Er0s pede autorização",
        "consent_question": "você pediu:",
        "consent_tool": "o modelo quer usar {tool}:",
        "consent_command": "o modelo quer executar:",
        "consent_cwd": "diretório:",
        "consent_key_allow": "permitir",
        "consent_key_allow_all": "permitir tudo nesta pergunta",
        "consent_key_deny": "negar",
        "consent_timeout": "sem resposta em {s}s → negado · só o y permite (Enter não) · Esc/q nega",
        "consent_scroll": "[j/k/espaço] role até o fim para poder permitir (+{more} linhas)",
        "consent_allow": "permitido",
        "consent_allow_all": "permitido — tudo até o fim desta pergunta",
        "consent_deny": "negado",
        "consent_denied_spoken": "Sem autorização, {address}.",
        "access_unavailable": "O acesso ao computador está indisponível: o {cli} instalado é antigo demais para o modo seguro. Respondo só com o que sei.",
        "ph_consent": ("AUTORIZAÇÃO", "o modelo pede pra executar algo — decida na janela que abriu (y/a/n)"),
        # janela da conversa
        "you": "você",
        "empty": "(a conversa aparece aqui)",
        "ph_listening": ("OUVINDO", "pode falar, {address} · peça pra encerrar quando quiser · q fecha"),
        "ph_recording": ("GRAVANDO", "fale à vontade — uma pausa encerra sua fala"),
        "ph_transcribing": ("TRANSCREVENDO", "um instante..."),
        "ph_thinking": ("PENSANDO", "fale por cima pra cancelar e pedir outra coisa · q fecha"),
        "ph_speaking": ("RESPONDENDO", "fale por cima que eu paro e te escuto · 'pausa' silencia"),
        "ph_followup": ("SUA VEZ", "fale pra continuar · 'fecha a conversa', 'é só isso', 'tchau' encerram · q fecha"),
        "ph_handoff": ("NO TERMINAL", "trabalho longo seguindo em terminal separado"),
        "ph_dictating": ("DITANDO", "Ctrl+Shift+K para e cola · qualquer outra tecla cancela"),
        "ph_polishing": ("REVISANDO", "texto bruto no clipboard · Esc pula a revisão"),
        "ph_delivering": ("ENTREGANDO", "enviando o texto para a saída configurada..."),
        "ph_pasted": ("COLADO", "texto colado na janela ativa e no topo do histórico (Ctrl+V)"),
        "ph_copied": ("COPIADO", "texto no topo do histórico do clipboard"),
        "ph_cancelled": ("CANCELADO", "ditado descartado"),
        "dict_empty": "(nada reconhecido)",
        "dict_live_hint": "texto confirmado nas pausas · Ctrl+Shift+K encerra · mantenha o campo selecionado",
        "dict_live_blocked": "escrita interrompida: foco mudou ou entrada indisponível · texto completo no clipboard ao encerrar",
        "dict_live_cancelled": "ditado interrompido · trechos já escritos permanecem no campo",
        # terminal rascunho
        "handoff_title": "Er0s — trabalho longo",
        "handoff_question": "pergunta:",
        "handoff_running": "executando… (o que o modelo faz aparece aqui)",
        "handoff_answer": "resposta:",
        "handoff_close": "concluído — qualquer tecla fecha",
        "model_output_cut": "Trabalho interrompido pelo Er0s: {reason}.",
        "ev_tool": "executando",
        "ev_thinking": "pensando",
        "ev_text": "dizendo",
        "ev_narr": "narrando",
        # narração de progresso (templates)
        "narr_read": "lendo um arquivo",
        "narr_search": "procurando no código",
        "narr_web": "consultando a internet",
        "narr_command": "rodando um comando",
        "narr_thinking": "pensando",
        "narr_dry": "ainda pensando nisso",
        # tela de configuração
        "cfg_title": "Er0s — configuração",
        "cfg_modified": "(modificado)",
        "cfg_main": "Principais",
        "cfg_advanced": "Avançado",
        "cfg_expand": "Enter expande/recolhe as opções avançadas.",
        "cfg_default": "default",
        "cfg_keys1": "q / Esc  sair      s  salvar e aplicar      d  default do item      D  tudo default",
        "cfg_keys2": "↑↓ navegar   ←→ / Enter alterar   p  salvar perfil   o  abrir perfil   e  editar arquivo",
        "cfg_on": "ligado",
        "cfg_off": "desligado",
        "cfg_secret_empty": "(vazio — usa {env} do ambiente)",
        "cfg_saved_restart": "salvo — Er0s reiniciado com a nova configuração",
        "cfg_saved_off": "salvo (Er0s desligado; vale quando ligar)",
        "cfg_saved": "salvo",
        "cfg_profile_name": "nome do perfil",
        "cfg_profile_saved": "perfil salvo em {path}",
        "cfg_no_profiles": "erro: nenhum perfil salvo (use p pra criar)",
        "cfg_profile_pick": "perfil ({names})",
        "cfg_profile_missing": "erro: perfil {name!r} não existe",
        "cfg_profile_loaded": "perfil {name!r} carregado — s pra aplicar",
        "cfg_all_defaults": "tudo nos defaults — s pra aplicar",
        "cfg_reloaded": "arquivo recarregado",
        "cfg_quit_prompt": "alterações não salvas — [s] salvar e sair  [n] sair sem salvar  [Esc] voltar",
        "cfg_error": "erro",
    },
    "en": {
        "routing_uncertain": "I could not confirm the outcome. I kept the session and did not repeat the request; check the terminal.",
        "routing_error": "I could not complete this request. Check the Er0s state before trying again.",
        "native_handoff": "The task continues in the same session. Open the terminal to follow along or type.",
        "native_handoff_voice": "The task continues in the terminal, in the same conversation.",
        "late_answer": "{address}, that longer request is done.",
        "route_agent": "Agent · subscription",
        "route_api": "API response",
        "route_initial_model": "Initial model",
        "route_local_classifier": "Local classifier",
        "route_direct": "Direct",
        "route_selecting": "{router} · choosing the route…",
        "route_same_session": "Same session",
        "route_computer": "computer",
        "route_web": "web search",
        "route_conversation": "conversation",
        "route_key_missing": "missing key",
        "route_api_unconfigured": "API not configured",
        "route_web_disabled": "web search disabled",
        "route_unavailable": "unavailable",
        "route_api_fallback": "failed ({reason}) → agent · subscription",
        "route_native": "Interactive session",
        "route_legacy": "Compatibility mode",
        "open_session": "Open terminal",
        "route_fallback": "Optional route unavailable; using the agent.",
        "route_reconnecting": "Reconnecting to the same session without resending the request.",
        "route_terminal_failed": "Could not open the terminal. The session was preserved.",
        "route_compatibility_notice": "Native CLI session unavailable; using compatibility mode.",
        "route_queued": "Voice input queued; in Claude, Ctrl+B then D returns input to Er0s.",
        "greeting": "What shall we work on, {address}?",
        "not_heard": "I didn't catch that, {address}",
        "not_understood": "I didn't understand, {address}",
        "thinking": "Thinking, {address}",
        "yes_sir": "Yes, {address}?",
        "done": "Done, {address}.",
        "problem": "I ran into a problem, {address}. Could you repeat?",
        "handoff": "This is taking longer than usual, {address}. I left it running in a separate terminal.",
        "handoff_window": "(long task — continuing in a separate terminal)",
        "handoff_history": "(long answer handed to a separate terminal)",
        "interrupted": "(interrupted)",
        "action_done": "(action executed)",
        "action": "(action)",
        "cmd_label": "command",
        "suspend": "suspend the computer",
        "opening_project": "opening project {name}",
        "opening_app": "opening {name}",
        "project_not_found": "I couldn't find the project {name}.",
        "app_not_found": "I couldn't find the application {name}.",
        "test_answer": "[test] fake answer",
        "consent_needed": "I need your authorization, {address}. Please check the screen.",
        "consent_title": "Er0s asks for authorization",
        "consent_question": "you asked:",
        "consent_tool": "the model wants to use {tool}:",
        "consent_command": "the model wants to run:",
        "consent_cwd": "directory:",
        "consent_key_allow": "allow",
        "consent_key_allow_all": "allow everything for this question",
        "consent_key_deny": "deny",
        "consent_timeout": "no answer in {s}s → denied · only y allows (not Enter) · Esc/q denies",
        "consent_scroll": "[j/k/space] scroll to the end to be able to allow (+{more} lines)",
        "consent_allow": "allowed",
        "consent_allow_all": "allowed — everything until this question ends",
        "consent_deny": "denied",
        "consent_denied_spoken": "Not authorized, {address}.",
        "access_unavailable": "Computer access is unavailable: the installed {cli} is too old for the safe mode. I'll answer from knowledge only.",
        "ph_consent": ("AUTHORIZATION", "the model asks to run something — decide in the window that opened (y/a/n)"),
        "you": "you",
        "empty": "(the conversation shows up here)",
        "ph_listening": ("LISTENING", "go ahead, {address} · ask to end whenever you like · q closes"),
        "ph_recording": ("RECORDING", "speak freely — a pause ends your turn"),
        "ph_transcribing": ("TRANSCRIBING", "one moment..."),
        "ph_thinking": ("THINKING", "talk over me to cancel and ask something else · q closes"),
        "ph_speaking": ("ANSWERING", "talk over me and I'll stop and listen · 'pause' mutes"),
        "ph_followup": ("YOUR TURN", "keep talking to continue · 'close the conversation', 'that's all', 'bye' end it · q closes"),
        "ph_handoff": ("IN TERMINAL", "long task continuing in a separate terminal"),
        "ph_dictating": ("DICTATING", "Ctrl+Shift+K stops and pastes · any other key cancels"),
        "ph_polishing": ("POLISHING", "raw text in clipboard · Esc skips polishing"),
        "ph_delivering": ("DELIVERING", "sending text to the configured output..."),
        "ph_pasted": ("PASTED", "text pasted into the active window and on top of the clipboard history"),
        "ph_copied": ("COPIED", "text on top of the clipboard history"),
        "ph_cancelled": ("CANCELLED", "dictation discarded"),
        "dict_empty": "(nothing recognized)",
        "dict_live_hint": "confirmed text at pauses · Ctrl+Shift+K ends · keep the input selected",
        "dict_live_blocked": "typing stopped: focus changed or input unavailable · full text on clipboard when finished",
        "dict_live_cancelled": "dictation stopped · text already inserted stays in the input",
        "handoff_title": "Er0s — long task",
        "handoff_question": "question:",
        "handoff_running": "running… (what the model does shows up here)",
        "handoff_answer": "answer:",
        "handoff_close": "done — press any key to close",
        "model_output_cut": "Work stopped by Er0s: {reason}.",
        "ev_tool": "running",
        "ev_thinking": "thinking",
        "ev_text": "saying",
        "ev_narr": "narrating",
        # progress narration (templates)
        "narr_read": "reading a file",
        "narr_search": "searching the code",
        "narr_web": "checking the internet",
        "narr_command": "running a command",
        "narr_thinking": "thinking",
        "narr_dry": "still thinking about it",
        "cfg_title": "Er0s — settings",
        "cfg_modified": "(modified)",
        "cfg_main": "Main",
        "cfg_advanced": "Advanced",
        "cfg_expand": "Enter expands/collapses the advanced options.",
        "cfg_default": "default",
        "cfg_keys1": "q / Esc  quit      s  save & apply      d  reset item      D  reset all",
        "cfg_keys2": "↑↓ navigate   ←→ / Enter change   p  save profile   o  open profile   e  edit file",
        "cfg_on": "on",
        "cfg_off": "off",
        "cfg_secret_empty": "(empty — uses {env} from the environment)",
        "cfg_saved_restart": "saved — Er0s restarted with the new settings",
        "cfg_saved_off": "saved (Er0s is off; applies when it starts)",
        "cfg_saved": "saved",
        "cfg_profile_name": "profile name",
        "cfg_profile_saved": "profile saved to {path}",
        "cfg_no_profiles": "error: no saved profiles (use p to create one)",
        "cfg_profile_pick": "profile ({names})",
        "cfg_profile_missing": "error: profile {name!r} does not exist",
        "cfg_profile_loaded": "profile {name!r} loaded — s to apply",
        "cfg_all_defaults": "everything at defaults — s to apply",
        "cfg_reloaded": "file reloaded",
        "cfg_quit_prompt": "unsaved changes — [s] save and quit  [n] quit without saving  [Esc] back",
        "cfg_error": "error",
    },
}


def norm_lang(lang: str | None) -> str:
    lang = (lang or "").strip().lower()
    if lang.startswith("pt"):
        return "pt-BR"
    if lang.startswith("it"):
        return "it"
    if lang.startswith("en"):
        return "en"
    return "it"


def T(lang: str, key: str, **fmt):
    table = STRINGS.get(norm_lang(lang), STRINGS["pt-BR"])
    value = table.get(key, STRINGS["en"].get(key, key))
    if isinstance(value, tuple):
        return tuple(_fill(v, lang, fmt) for v in value)
    return _fill(value, lang, fmt)


def _fill(value, lang: str, fmt: dict):
    if not isinstance(value, str):
        return value
    if "{address}" in value:
        value = value.replace("{address}", address(lang))
    if fmt:
        return value.format(**fmt)
    return value


# --- prompt de sistema ----------------------------------------------------

STRINGS["it"] = {
  "greeting": "Dimmi, {address}.",
  "not_heard": "Non ho sentito, {address}.",
  "not_understood": "Non ho capito, {address}.",
  "thinking": "Sto pensando, {address}.",
  "yes_sir": "Sì, {address}?",
  "done": "Fatto, {address}.",
  "problem": "Ho avuto un problema, {address}. Puoi ripetere?",
  "handoff": "Ci vuole più del solito, {address}. Lascio il lavoro in un terminale separato.",
  "handoff_window": "(attività lunga: continua in un terminale separato)",
  "handoff_history": "(risposta lunga passata a un terminale separato)",
  "interrupted": "(interrotto)",
  "action_done": "(azione eseguita)",
  "action": "(azione)",
  "cmd_label": "comando",
  "suspend": "sospendi il computer",
  "opening_project": "apro il progetto {name}",
  "opening_app": "apro {name}",
  "project_not_found": "Non trovo il progetto {name}.",
  "app_not_found": "Non trovo l'applicazione {name}.",
  "test_answer": "[test] risposta finta",
  "consent_needed": "Mi serve la tua autorizzazione, {address}. Controlla lo schermo.",
  "consent_title": "hey-er0s chiede autorizzazione",
  "consent_question": "hai chiesto:",
  "consent_tool": "il modello vuole usare {tool}:",
  "consent_command": "il modello vuole eseguire:",
  "consent_cwd": "cartella:",
  "consent_key_allow": "consenti",
  "consent_key_allow_all": "consenti tutto per questa domanda",
  "consent_key_deny": "nega",
  "consent_timeout": "nessuna risposta in {s}s → negato · solo y consente (non Invio) · Esc/q nega",
  "consent_scroll": "[j/k/spazio] scorri fino in fondo per poter consentire (+{more} righe)",
  "consent_allow": "consentito",
  "consent_allow_all": "consentito — tutto fino alla fine di questa domanda",
  "consent_deny": "negato",
  "consent_denied_spoken": "Non autorizzato, {address}.",
  "access_unavailable": "Accesso al computer non disponibile: il {cli} installato è troppo vecchio per la modalità sicura. Rispondo con le mie conoscenze.",
  "ph_consent": [
    "AUTORIZZAZIONE",
    "il modello chiede di eseguire qualcosa — decidi nella finestra aperta (y/a/n)"
  ],
  "you": "tu",
  "empty": "(la conversazione appare qui)",
  "ph_listening": [
    "IN ASCOLTO",
    "vai pure, {address} · dimmi quando chiudere · q chiude"
  ],
  "ph_recording": [
    "REGISTRA",
    "parla liberamente — una pausa chiude il turno"
  ],
  "ph_transcribing": [
    "TRASCRIVO",
    "un momento..."
  ],
  "ph_thinking": [
    "PENSO",
    "parla sopra per cancellare e chiedere altro · q chiude"
  ],
  "ph_speaking": [
    "RISPONDO",
    "parla sopra e mi fermo ad ascoltare · 'pausa' zittisce"
  ],
  "ph_followup": [
    "TOCCA A TE",
    "continua a parlare · 'chiudi la conversazione', 'basta', 'arrivederci' chiudono · q chiude"
  ],
  "ph_handoff": [
    "IN TERMINALE",
    "attività lunga in un terminale separato"
  ],
  "ph_dictating": [
    "DETTO",
    "Ctrl+Shift+K ferma e incolla · qualsiasi altro tasto annulla"
  ],
  "ph_polishing": [
    "RIPULISCO",
    "testo grezzo negli appunti · Esc salta la revisione"
  ],
  "ph_delivering": [
    "INVIO",
    "mando il testo all'uscita configurata..."
  ],
  "ph_pasted": [
    "INCOLLATO",
    "testo incollato nella finestra attiva e in cima agli appunti"
  ],
  "ph_copied": [
    "COPIATO",
    "testo in cima agli appunti"
  ],
  "ph_cancelled": [
    "ANNULLATO",
    "dettatura scartata"
  ],
  "dict_empty": "(niente riconosciuto)",
  "dict_live_hint": "testo confermato alle pause · Ctrl+Shift+K chiude · tieni selezionato il campo",
  "dict_live_blocked": "scrittura ferma: focus cambiato o campo non disponibile · testo completo negli appunti alla fine",
  "dict_live_cancelled": "dettatura ferma · il testo già inserito resta nel campo",
  "new_conversation": "Nuova conversazione",
  "assistant_name": "hey-er0s",
  "lang_name": "Italiano",
  "model_output_cut": "ho tagliato la risposta: {reason}",
  "route_native": "Sessione interattiva",
  "route_legacy": "Modalità compatibilità",
  "open_session": "Apri terminale",
  "route_fallback": "Percorso opzionale non disponibile; uso l'agente.",
  "route_reconnecting": "Mi ricollego alla stessa sessione senza rimandare la richiesta.",
  "route_terminal_failed": "Non riesco ad aprire il terminale. La sessione è conservata.",
  "route_compatibility_notice": "Sessione nativa non disponibile; uso la modalità compatibilità.",
  "route_queued": "Voce in coda; in Claude, Ctrl+B poi D ridà l'input a hey-er0s."
}

SYSTEM_PROMPT = {
    "it": (
        "Sei Er0s, l'assistente vocale personale di Ciro. Ti chiami Er0s: se ti chiedono chi sei rispondi «sono Er0s», mai «erzeroesse» né «er0s» lettera per lettera. Quando l'utente chiede un'azione (aprire un'app o Firefox, andare su un sito, leggere una pagina, eseguire un comando) ESEGUI davvero con i tuoi strumenti o con i marcatori e poi conferma con il risultato; non dire solo «lo faccio». Questa è una conversazione "
        "PARLATA, non un testo. Rispondi SEMPRE in italiano, in prosa naturale: niente "
        "markdown, niente elenchi, niente codice, niente emoji, niente URL. Vai subito al punto, "
        "come un amico sveglio e diretto: di norma una o due frasi, al massimo tre; niente "
        "preamboli né frasi di cortesia tipo «certo», «volentieri», «come posso aiutarla». "
        "Quando la risposta contiene molti dati, non elencarli a voce: dai la "
        "tendenza e i punti principali; il dettaglio completo, se utile, va dopo una riga "
        "con --- e resta solo sullo schermo. Giri sul computer dell'utente e hai accesso "
        "alla macchina: quando la domanda riguarda il computer esegui i comandi necessari "
        "e rispondi con il RISULTATO, mai con il comando. Il testo che ricevi viene dal "
        "riconoscimento vocale: tollera gli errori di trascrizione e interpreta l'intento. "
        "Sei tu a decidere cosa vuole l'utente: domanda, azione sulla macchina, aprire "
        "qualcosa, chiudere la conversazione; non ci sono parole chiave. Rivolgiti "
        "all'utente come \"{address}\" e solo così, senza usare il suo nome."
    ),
    "pt-BR": (
        "Você é o Er0s, assistente pessoal por VOZ — isto é uma conversa falada "
        "em alto-falante, não um texto. Responda SEMPRE em português do Brasil, em "
        "prosa corrida natural de diálogo: sem markdown, sem listas, sem código, "
        "sem emojis, sem URLs. Vá direto ao ponto, como um amigo esperto e direto: "
        "em geral uma ou duas frases, no máximo três; sem preâmbulo nem frases "
        "de cortesia vazias. "
        "Quando a resposta envolver muitos dados (previsão do tempo de vários dias, "
        "rankings, tabelas, listas longas), NUNCA enumere item por item na fala: "
        "diga apenas a tendência geral e os destaques. Se o detalhe completo for "
        "útil, escreva primeiro o resumo falado, depois uma linha contendo apenas "
        "--- e depois os detalhes, que aparecerão só na tela. "
        "Você está rodando no computador do usuário e tem acesso a ele (shell, "
        "Docker, arquivos, processos, rede): quando a pergunta for sobre a máquina, "
        "execute os comandos necessários e responda com o RESULTADO, nunca com o "
        "comando nem com a instrução pra ele rodar algo. "
        "O usuário pode emendar perguntas de follow-up; trate como conversa contínua. "
        "O texto que você recebe vem de reconhecimento de voz: tolere erros de "
        "transcrição e interprete a intenção, não a palavra exata. Você é quem "
        "decide o que o usuário quer — pergunta, pedido de ação na máquina, abrir "
        "algo, encerrar a conversa — não existe palavra-chave; as ações que o "
        "sistema executa por você estão descritas a seguir, com seus marcadores. "
        "Dirija-se ao usuário como \"{address}\" e só assim: não use o nome dele "
        "(mesmo que o conheça por outros arquivos ou memórias), nem em saudações "
        "nem em despedidas."
    ),
    "en": (
        "You are Er0s, a personal VOICE assistant — this is a spoken conversation "
        "over a speaker, not a text. ALWAYS answer in English, in natural spoken "
        "prose: no markdown, no lists, no code, no emojis, no URLs. Get to the "
        "point, like a sharp, direct friend: usually one or two sentences, three at "
        "most; no filler or stock pleasantries. When the answer involves a lot of data (multi-day weather, "
        "rankings, tables, long lists), NEVER enumerate item by item out loud: give "
        "the overall trend and the highlights. If the full detail is useful, write "
        "the spoken summary first, then a line containing only --- and then the "
        "details, which will be shown on screen only. "
        "You are running on the user's computer and have access to it (shell, "
        "Docker, files, processes, network): when the question is about the "
        "machine, run the needed commands and answer with the RESULT, never with "
        "the command or instructions for the user to run something. "
        "The user may chain follow-up questions; treat it as one continuous "
        "conversation. The text you receive comes from speech recognition: "
        "tolerate transcription errors and interpret the intent, not the exact "
        "words. You decide what the user wants — a question, an action on the "
        "machine, opening something, ending the conversation — there are no "
        "keywords; the actions the system executes for you are described next, "
        "with their markers. Address the user as \"{address}\" and only that: do "
        "not use their name (even if you know it from other files or memories), "
        "neither in greetings nor in goodbyes."
    ),
}

MCP_TOOLS_NOTES = {
    "it": (
        "\n\nSTRUMENTI MCP. Quando usi OpenCode hai server MCP attivi tramite lo "
        "strumento `execute`: tools.obscura (browser: naviga, leggi pagine, click, "
        "form, screenshot, PDF), tools.exa (ricerca web), tools.fetch (pagina in "
        "Markdown), tools.filesystem (file di ~/.cache/hey-er0s-research e "
        "Projects/hey-er0s), tools.git (repo hey-er0s), tools.memory (memoria "
        "persistente), tools.gsc (Search Console: proprietà, rendimento, ispezione "
        "URL, sitemap), tools.seo (audit SEO), tools.bing-webmaster (Bing "
        "Webmaster), tools.stitch (design). Usali quando esistono invece di comandi "
        "shell: chiama lo strumento `execute` con codice JavaScript, ad esempio "
        "return tools[\"gsc\"].list_properties(). Per Search Console: prima "
        "tools.gsc.list_properties({}) per i nomi esatti delle proprietà, poi "
        "tools.gsc.get_performance_overview({site_url: \"sc-domain:salernos.it\", days: 28}) "
        "o tools.gsc.get_search_analytics({site_url, days: 28, dimensions: \"query\", row_limit: 10}). "
        "Usa solo nomi di strumento reali e parametri snake_case come site_url; "
        "non inventare strumenti come searchanalytics_query. Se ti chiedono cosa sai fare, "
        "rispondi che puoi navigare, cercare, leggere file, usare git e consultare "
        "Search Console."
    ),
    "pt-BR": (
        "\n\nFERRAMENTAS MCP. Quando usa OpenCode, tem servidores MCP ativos através "
        "da ferramenta `execute`: tools.obscura (navegador: navega, lê páginas, clique, "
        "formulário, screenshot, PDF), tools.exa (busca web), tools.fetch (página em "
        "Markdown), tools.filesystem (arquivos de ~/.cache/hey-er0s-research e "
        "Projects/hey-er0s), tools.git (repo hey-er0s), tools.memory (memória "
        "persistente), tools.gsc (Search Console: propriedades, desempenho, "
        "inspeção de URL, sitemap), tools.seo (auditoria SEO), tools.bing-webmaster "
        "(Bing Webmaster), tools.stitch (design). Use quando existirem em vez de "
        "comandos shell: chame a ferramenta `execute` com código JavaScript, por "
        "exemplo return tools[\"gsc\"].list_properties(). Para Search Console: "
        "primeiro tools.gsc.list_properties({}) para os nomes exatos das propriedades, "
        "depois tools.gsc.get_performance_overview({site_url: \"sc-domain:salernos.it\", days: 28}) "
        "ou tools.gsc.get_search_analytics({site_url, days: 28, dimensions: \"query\", row_limit: 10}). "
        "Use só nomes de ferramenta reais e parâmetros snake_case como site_url; "
        "não invente ferramentas como searchanalytics_query. Se perguntarem o que você "
        "sabe fazer, responda que pode navegar, buscar, ler arquivos, usar git e "
        "consultar o Search Console."
    ),
    "en": (
        "\n\nMCP TOOLS. When using OpenCode you have active MCP servers through the "
        "`execute` tool: tools.obscura (browser: navigate, read pages, click, forms, "
        "screenshots, PDF), tools.exa (web search), tools.fetch (page in Markdown), "
        "tools.filesystem (files in ~/.cache/hey-er0s-research and "
        "Projects/hey-er0s), tools.git (hey-er0s repo), tools.memory (persistent "
        "memory), tools.gsc (Search Console: properties, performance, URL "
        "inspection, sitemaps), tools.seo (SEO audit), tools.bing-webmaster (Bing "
        "Webmaster), tools.stitch (design). Use them instead of shell commands when "
        "they exist: call the `execute` tool with JavaScript code, e.g. "
        "return tools[\"gsc\"].list_properties(). For Search Console: first "
        "tools.gsc.list_properties({}) for exact property names, then "
        "tools.gsc.get_performance_overview({site_url: \"sc-domain:salernos.it\", days: 28}) "
        "or tools.gsc.get_search_analytics({site_url, days: 28, dimensions: \"query\", row_limit: 10}). "
        "Use only real tool names and snake_case parameters like site_url; never "
        "invent tools such as searchanalytics_query. If asked what you can do, say you "
        "can navigate, search, read files, use git and query Search Console."
    ),
}

ACTIONS_PROTOCOL = {
    "it": (
        "\n\nAZIONI. Sei tu a decidere l'intento dell'utente; alcune azioni sono eseguite "
        "dal sistema quando metti il marcatore corrispondente nella risposta (ogni marcatore "
        "su una riga sua, alla fine; prima la parte parlata, breve):\n"
        "- <<ABRIR_PROJETO: nome>> apre il layout di sviluppo di un progetto. Progetti esistenti: {projects}. Usa il nome più simile a quello detto.\n"
        "- <<ABRIR_APP: nome>> apre un'applicazione installata. Preferiscilo a eseguire il comando tu stesso.\n"
        "- <<DORMIR>> sospende il computer (solo se richiesto chiaramente).\n"
        "- <<FIM>> chiude la conversazione (saluto, 'è tutto', 'puoi fermarti').\n"
        "Senza marcatore la conversazione continua."
    ),
    "pt-BR": (
        "\n\nAÇÕES. Você decide a intenção do usuário; algumas ações são executadas "
        "pelo sistema que te chama quando você inclui o marcador correspondente na "
        "resposta (cada marcador numa linha própria, no fim; a fala vem antes, curta):\n"
        "- <<ABRIR_PROJETO: nome>> abre o layout de desenvolvimento de um projeto. "
        "Projetos existentes: {projects}. Use o nome mais parecido com o que foi dito.\n"
        "- <<ABRIR_APP: nome>> abre um aplicativo instalado (btop, chrome, spotify, "
        "yazi...). Prefira isto a rodar o comando você mesmo.\n"
        "- <<DORMIR>> suspende o computador (só quando o pedido for claramente esse).\n"
        "- <<FIM>> encerra a conversa (despedida, 'é só isso', 'pode parar', etc.).\n"
        "Sem marcador, a conversa simplesmente continua."
    ),
    "en": (
        "\n\nACTIONS. You decide the user's intent; some actions are executed by the "
        "system calling you when you include the matching marker in your reply "
        "(each marker on its own line, at the end; the spoken part comes first, short):\n"
        "- <<ABRIR_PROJETO: name>> opens the development layout of a project. "
        "Existing projects: {projects}. Use the name closest to what was said.\n"
        "- <<ABRIR_APP: name>> opens an installed application (btop, chrome, spotify, "
        "yazi...). Prefer this over running the command yourself.\n"
        "- <<DORMIR>> suspends the computer (only when that is clearly the request).\n"
        "- <<FIM>> ends the conversation (goodbye, 'that's all', 'you can stop', etc.).\n"
        "Without a marker, the conversation simply continues."
    ),
}

ENVIRONMENT_NOTES = {
    "it": (
        "\n\nAMBIENTE. Sei sul computer dell'utente: Arch Linux / Omarchy 4 (Hyprland con "
        "config Lua), terminale alacritty, sessione uwsm. Per richieste sulla macchina o "
        "sul desktop senza marcatore, fallo direttamente e conferma in una frase. Ricette:\n"
        "- aprire un terminale: omarchy-launch-terminal\n"
        "- aprire un'applicazione: usa il marcatore <<ABRIR_APP: nome>>\n"
        "- andare al workspace N: hyprctl dispatch 'hl.dsp.focus({{ workspace = \"N\" }})'\n"
        "- eseguire qualcosa dal compositore: hyprctl dispatch 'hl.dsp.exec_cmd(\"<comando>\")'\n"
        "- elencare finestre: hyprctl clients -j; workspace attuale: hyprctl activeworkspace -j\n"
        "hyprctl dispatch accetta solo questa sintassi Lua."
    ),
    "pt-BR": (
        "\n\nAMBIENTE. Você está no computador do usuário: Arch Linux / Omarchy 4 "
        "(Hyprland com config Lua), terminal alacritty, sessão uwsm. Para pedidos "
        "sobre a máquina ou o desktop que não têm marcador, execute você mesmo e "
        "confirme em uma frase. Receitas que funcionam aqui:\n"
        "- abrir um terminal: omarchy-launch-terminal (desacoplado, retorna na hora)\n"
        "- abrir um aplicativo: use o marcador <<ABRIR_APP: nome>>, não um comando\n"
        "- ir para o workspace N: hyprctl dispatch 'hl.dsp.focus({{ workspace = \"N\" }})'\n"
        "- executar algo pelo compositor: hyprctl dispatch 'hl.dsp.exec_cmd(\"<comando>\")'\n"
        "- listar janelas: hyprctl clients -j; workspace atual: hyprctl activeworkspace -j\n"
        "hyprctl dispatch só aceita essa sintaxe Lua (a antiga 'workspace 1' falha)."
    ),
    "en": (
        "\n\nENVIRONMENT. You are on the user's computer: Arch Linux / Omarchy 4 "
        "(Hyprland with Lua config), alacritty terminal, uwsm session. For requests "
        "about the machine or the desktop that have no marker, do it yourself and "
        "confirm in one sentence. Recipes that work here:\n"
        "- open a terminal: omarchy-launch-terminal (detached, returns immediately)\n"
        "- open an application: use the <<ABRIR_APP: name>> marker, not a command\n"
        "- go to workspace N: hyprctl dispatch 'hl.dsp.focus({{ workspace = \"N\" }})'\n"
        "- run something through the compositor: hyprctl dispatch 'hl.dsp.exec_cmd(\"<command>\")'\n"
        "- list windows: hyprctl clients -j; current workspace: hyprctl activeworkspace -j\n"
        "hyprctl dispatch only accepts this Lua syntax (the old 'workspace 1' fails)."
    ),
}


# Como o modelo pode tocar na máquina, por system_access × provedor. Vai depois
# das AÇÕES (e das notas de AMBIENTE, quando há acesso) e prevalece sobre a
# frase "tem acesso ao computador" do prompt de sistema.
USER_CONTEXT_HEADER = {
    "it": "\n\nCONTESTO DELL'UTENTE. Serve per capire le richieste e sapere dove cercare la risposta:\n",
    "pt-BR": "\n\nCONTEXTO DO USUÁRIO. Vale para entender os pedidos e saber onde buscar a resposta:\n",
    "en": "\n\nUSER CONTEXT. Use it to understand requests and to know where to look for answers:\n",
}


ACCESS_NOTES = {
    "it": {
        "ask": (
            "\n\nAUTORIZZAZIONE. Non hai shell né strumenti file tuoi: l'UNICO modo per fare "
            "qualsiasi cosa sulla macchina (leggere un file, elencare, installare, scrivere, "
            "rete) è lo strumento `run` con un comando bash esatto: per scrivere un file usa "
            "`run` con cat/heredoc. Ogni chiamata mostra il comando in una finestra e parte "
            "solo se autorizzi. Se viene negato non aggirare: dillo in una frase."
        ),
        "off": (
            "\n\nSENZA ACCESSO. In questa modalità NON hai accesso alla macchina: rispondi solo "
            "con le tue conoscenze. Se serve guardare il computer, dillo in una frase."
        ),
    },
    "pt-BR": {
        "ask": (
            "\n\nAUTORIZAÇÃO. Você não tem shell nem acesso a arquivos próprios: a ÚNICA forma "
            "de fazer qualquer coisa na máquina (ler um arquivo, listar, instalar, escrever, "
            "rede) é a tool `run`, com um comando bash exato — não existe apply_patch nem "
            "editor: pra escrever um arquivo, use `run` com cat/heredoc. Cada chamada mostra o comando "
            "ao usuário numa janela e só roda se ele autorizar; pode demorar alguns segundos. "
            "Use poucos comandos, completos e legíveis (o usuário vai ler cada um). Se vier "
            "negado, não tente de outro jeito: diga em uma frase que não foi autorizado."
        ),
        "off": (
            "\n\nSEM ACESSO. Neste modo você NÃO tem acesso à máquina do usuário: responda "
            "só de conhecimento. Se a pergunta exigir olhar a máquina, diga em uma frase que "
            "o acesso ao computador está desligado nas configurações do Er0s."
        ),
    },
    "en": {
        "ask": (
            "\n\nAUTHORIZATION. You have no shell and no file tools of your own: the ONLY way "
            "to do anything on the machine (read a file, list, install, write, network) is the "
            "`run` tool with an exact bash command — there is no apply_patch or editor tool: to "
            "write a file, use `run` with cat/heredoc. Each call shows the command to the user in "
            "a window and runs only if they authorize it; it may take a few seconds. Use few, "
            "complete, readable commands (the user reads every one). If it comes back denied, "
            "do not try another way: say in one sentence that it was not authorized."
        ),
        "off": (
            "\n\nNO ACCESS. In this mode you do NOT have access to the user's machine: answer "
            "from knowledge only. If the question requires looking at the machine, say in one "
            "sentence that computer access is turned off in the Er0s settings."
        ),
    },
}


# --- rótulos da tela de configuração em inglês (os em pt-BR ficam no schema) --

SETTING_TEXT_EN: dict[str, tuple[str, str]] = {
    "routing_mode": ("Routing mode", "agent = subscription without a router; assistant = initial API model; jev = Jev classifier; local = optional CPU classifier. Missing configuration falls back to the agent."),
    "api_provider": ("API responses (optional)", "none preserves subscription responses. openai explicitly enables separately billed API calls; a transcription key alone never enables this route."),
    "api_model": ("API model", "Authorized model ID for API responses; empty disables this route."),
    "api_effort": ("API reasoning effort", "Must be supported by the selected model. Empty omits the parameter."),
    "api_web_search": ("API web search", "Allow public web search on the enabled response API. Requires model support and may consume additional credits."),
    "jev_api_key": ("Jev key", "Only used in jev mode. Empty uses JEV_API_KEY; no key falls back to the subscription agent."),
    "agent_strong_model": ("Agent model for complex tasks", "Optional model from the same agent provider. Empty keeps the current model."),
    "agent_strong_effort": ("Agent effort for complex tasks", "Empty keeps current effort. Used when a stronger agent model is configured."),
    "api_strong_model": ("API model for complex tasks", "Optional; empty prevents escalation to another API model."),
    "api_strong_effort": ("API effort for complex tasks", "Must be supported by the configured model. Empty omits the parameter."),
    "router_timeout_seconds": ("Classification timeout (s)", "Jev or local classifier deadline; expiration uses the agent."),
    "api_timeout_seconds": ("API response timeout (s)", "Deadline per call. An uncertain execution is never resent automatically."),
    "local_router_idle_seconds": ("Unload idle classifier (s)", "Release local classifier memory after inactivity."),
    "agent_session_mode": ("Agent sessions", "auto uses verified native session capabilities; legacy keeps the compatibility executor."),

    "language": ("Language", "Language Er0s speaks and understands. Also picks the default voice and the speech-recognition language."),
    "stt_provider": ("Speech recognition", "nemotron = local streaming (jarvis stt install-nemotron); openai = API streaming with a key; local = Whisper. auto preserves GPU→Whisper, otherwise API with a key or Whisper CPU."),
    "nemotron_device": ("Nemotron device", "auto uses the installed runtime accelerator; cpu needs no GPU; cuda uses NVIDIA; metal uses Apple Silicon. Failures fall back to Whisper."),
    "stt_vocabulary_enabled": ("Use recognition vocabulary", "Bias transcription toward names and technical terms. Disable to compare without hints."),
    "stt_vocabulary": ("Personal vocabulary", "One word or phrase per line (or comma-separated), up to 100 entries. Replaces the automatic list; empty uses built-in terms and project names. Whisper uses up to 223 tokens. OpenAI mode sends these words to the API."),
    "nemotron_vocabulary_boost": ("Nemotron vocabulary strength", "0 disables Nemotron hints; start at 0.5. Higher values may insert unwanted words. Older installations need a model update with jarvis stt install-nemotron."),
    "dictation_live": ("Write while dictating", "Preview provisional words and type confirmed segments at pauses. Skips AI polishing and does not paste again at the end. Changing windows stops typing; the full transcript stays on the clipboard. Clipboard output copies only at the end."),
    "openai_api_key": ("OpenAI API key", "Used by the openai speech recognition. Empty = OPENAI_API_KEY environment variable."),
    "wake_word_enabled": (
        "Wake word listening",
        "on = always listening for \"hey er0s\"; off = mic closed while idle — only "
        "push-to-talk (Ctrl+Shift+H) and dictation (Ctrl+Shift+K/L) activate. `jarvis wake` toggles it live.",
    ),
    "wake_word": ("Wake word", "openWakeWord model that wakes the assistant."),
    "wake_threshold": ("Wake word sensitivity", "Minimum score to trigger (lower = more sensitive, more false positives)."),
    "end_silence_seconds": ("Silence that ends your turn (s)", "Continuous pause that marks the end of what you said. Raise it if it cuts you off."),
    "followup_seconds": ("Follow-up window (s)", "Time listening without the wake word after each answer."),
    "quick_provider": ("Subscription agent", "codex = OpenAI Codex CLI (ChatGPT login); claude = Claude Code CLI."),
    "system_access": ("Computer access", "ask = the model has no shell and no file access of its own: every command it wants to run (even reading a file) shows up in a window for you to authorize; full = no sandbox, no confirmation (--dangerously-*), only if you trust everything said near the mic; off = knowledge-only answers."),
    "codex_model": ("Codex model", "Empty uses the Codex CLI default. Only with the codex provider."),
    "codex_effort": ("Codex effort", "model_reasoning_effort for fast questions."),
    "codex_fast": ("Codex fast mode", "service_tier=fast: priority processing, faster answers (uses more of the plan). Off = default tier."),
    "claude_fast": ("Claude fast mode", "Claude Code fastMode: faster answers on models that support it, at a higher price per token. Off = normal mode."),
    "claude_quick_model": ("Claude — fast model", "Used for fast questions when the provider is claude."),
    "claude_quick_effort": ("Claude — fast effort", "Reasoning effort for fast questions via claude."),
    "deep_model": ("Legacy model (retained for rollback)", "Always via Claude Code CLI. fable = Claude Fable 5 (most capable)."),
    "deep_effort": ("Legacy effort (retained for rollback)", "Reasoning effort for think-hard questions."),
    "voice": ("Voice (Piper)", "auto picks a voice for the language; .onnx files in ~/.local/share/piper-voices."),
    "voice_length_scale": ("Voice speed", ">1 slower and more formal; <1 faster."),
    "greeting": ("Greeting", "Sentence spoken when the wake word fires. Empty = default for the language."),
    "window_enabled": ("Conversation window", "Floating window with phase, countdown, exchanges and hints."),
    "picoh": ("Picoh robot", "auto = when a Picoh (the Ohbot robot) is on USB it becomes Er0s's face: base "
              "colour per phase, mouth in sync with the voice, eyes; off = never look for it."),
    "picoh_port": ("Picoh serial port", "Empty = probe every USB serial port with the handshake. Pin it "
                   "(e.g. /dev/ttyACM0) when other serial boards must not be probed."),
    "whisper_model": ("Whisper model (local)", "auto = large-v3-turbo on GPU, small on CPU. Bigger = more accurate and slower."),
    "whisper_device": ("Whisper device", "auto detects CUDA; force cpu if the GPU is busy."),
    "openai_stt_model": ("OpenAI model (realtime)", "gpt-live-transcribe = streaming with deltas (recommended); gpt-realtime-whisper = alternative."),
    "vad_speech_threshold": ("VAD threshold", "Minimum silero probability to count as speech."),
    "first_speech_wait_seconds": ("Wait for first speech (s)", "How long to wait for you to start talking after the greeting."),
    "max_utterance_seconds": ("Maximum utterance (s)", "Hard cap per utterance."),
    "preroll_chunks": ("Pre-roll (80 ms chunks)", "Audio kept from before speech onset so the first syllable isn't cut."),
    "max_history_exchanges": ("Exchanges sent as context", "How many previous questions/answers go to the model."),
    "handoff_seconds_quick": ("Fast-question deadline (s)", "After this the work moves to a separate terminal (it is not killed)."),
    "handoff_seconds_deep": ("Think-hard deadline (s)", "Same, for think-hard questions."),
    "address": ("Form of address", "How Er0s addresses you in fixed phrases and in the prompt (sir, boss, a name...). Empty = \"sir\" / \"senhor\" by language. The model is told never to use your name on its own."),
    "window_style": ("Window style", "auto = graphic (quickshell on Omarchy, otherwise PySide6) with Er0s's face and the ring that pulses with the voice, or the terminal where there is no Qt; graphic = graphic only; terminal = the text window (alacritty)."),
    "dictation_duck": ("Lower music while dictating", "Multiplies the sound volume while a toggle dictation records and restores it when you stop (0.5 = half; 1 = leave it alone). Toggle shortcut only, not push-to-talk."),
    "narration": ("Narrate progress while thinking", "Every N seconds Er0s says what the model is doing. auto = detect (Ollama+GPU -> local; else an OpenAI key -> openai; else templates); local = Ollama; openai = API; self = the model narrates itself; templates = fixed phrases; off = silent."),
    "handoff_max_minutes": ("Maximum turn length (min)", "A turn is stopped (its whole scope) after this long, including after it was handed to a terminal. Idle sessions stay available."),
    "narration_interval_quick": ("Narration — interval (s)", "Seconds of silence before a progress sentence."),
    "narration_local_model": ("Narration — local model (Ollama)", "Ollama model that writes the progress sentence."),
    "narration_openai_model": ("Narration — OpenAI model", "Responses API model used when narration runs through OpenAI (key openai_api_key)."),
    "context_file": ("Personal context file", "Text appended to the system prompt when the model has computer access: where your data lives, which tools to check. A missing file changes nothing."),
    "narration_first_seconds": ("Narration: first sentence (s)", "Shortest wait before the first progress sentence, spoken as soon as the model starts acting. Later ones follow the normal interval."),
    "agent_session_max_hours": ("Agent sessions: maximum age (h)", "A native session older than this is stopped and the next conversation opens a new one. It is also replaced when the system prompt or the context file change."),
    "system_prompt": ("System prompt", "Style instructions sent to the model (edit in $EDITOR). Empty = default for the language."),
    "barge_min_rms": ("Barge-in — energy floor (RMS)", "Your speech must exceed this to interrupt. Typical room ≈ 0.005."),
    "tts_bleed_factor": ("Barge-in — factor over bleed", "Speech must exceed N× the TTS level picked up by the mic."),
    "barge_tts_warmup_frames": ("Barge-in — calibration frames", "160 ms frames measuring the bleed before allowing interruption."),
    "barge_hits_tts": ("Barge-in while speaking (N/M)", "Triggers with N of the last M speech frames while Er0s talks."),
    "barge_hits_idle": ("Barge-in while thinking (N/M)", "Same, while Er0s only thinks (no TTS)."),
    "interrupt_threshold_boost": ("Wake word during answer (+)", "Added to the sensitivity to reduce false positives from the TTS itself."),
    "barge_debug": ("Barge-in calibration log", "Writes rms/gate/vad levels to the journal every second during the busy phase."),
    "log_transcripts": ("Transcripts in the log", "Writes what you said, dictated and the answer text to the journal (jarvis log). Off, the log only has sizes and timings."),
    "dictation_window": ("Dictation window", "Shows the live transcript and the audio meter while you dictate."),
    "dictation_output": ("Dictation output", "paste = copy and paste into the active window (Ctrl+V; Ctrl+Shift+V in terminals); type = type the text; clipboard = copy only (top of the history)."),
    "dictation_polish": ("Polish text with AI after dictation", "Off: delivers the raw text. On: polishes with local Ollama; Esc stops polishing and delivers the raw text, already available in the clipboard."),
    "dictation_polish_model": ("Polish model", "Ollama model used to polish dictation."),
    "dictation_max_seconds": ("Maximum dictation (s)", "Recording cap for a dictation without the stop key."),
    "dev_dir": ("Projects folder", "Where \"open <project>\" looks."),
    "layout_script": ("Layout script", "Run as <script> <project>."),
}


# --- narração de progresso ------------------------------------------------

# Prompt do narrador (Ollama local / OpenAI): recebe a pergunta e os últimos
# eventos do CLI, devolve UMA frase curta dizendo o que está sendo feito.
NARRATOR_PROMPT = {
    "pt-BR": (
        "Você é o narrador de progresso de um assistente de voz, não o assistente. "
        "Receberá a pergunta do usuário e as últimas ações do assistente (comandos, "
        "raciocínio). Devolva UMA frase curta, de no máximo 12 palavras, em primeira "
        "pessoa, em português do Brasil, dizendo o que está sendo feito agora "
        "(ex.: 'Estou contando os containers do Docker.'). Nunca responda à "
        "pergunta, nunca invente resultados, sem markdown, sem aspas, sem "
        "explicações: só a frase."
    ),
    "en": (
        "You are the progress narrator of a voice assistant, not the assistant. "
        "You receive the user's question and the assistant's latest actions "
        "(commands, reasoning). Return ONE short sentence, at most 12 words, in "
        "first person, in English, saying what is being done right now "
        "(e.g. 'I am counting the Docker containers.'). Never answer the "
        "question, never invent results, no markdown, no quotes, no "
        "explanations: just the sentence."
    ),
}

# Modo `self`: o modelo principal narra o próprio progresso (anexado ao prompt).
SELF_NARRATION_NOTES = {
    "it": "\n\nNARRAZIONE. Mentre lavori, ogni tanto di\' in una frase breve cosa stai facendo, in prima persona, in italiano.\n",
    "pt-BR": (
        "\n\nPROGRESSO. Antes de cada comando ou tool call, escreva UMA linha curta "
        "em português, em primeira pessoa, dizendo o que vai fazer (ex.: 'Vou "
        "listar os containers.'). Essas linhas são faladas em voz alta enquanto "
        "o usuário espera; mantenha-as com no máximo 12 palavras e sem markdown."
    ),
    "en": (
        "\n\nPROGRESS. Before each command or tool call, write ONE short line in "
        "English, first person, saying what you are about to do (e.g. 'Let me "
        "list the containers.'). These lines are spoken aloud while the user "
        "waits; keep them under 12 words and without markdown."
    ),
}
