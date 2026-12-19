import QtQuick
import qs.Commons
// Qualificado: desde o Qt 6.12 um `Color` solto resolve para o tipo Color do próprio QtQuick.
import qs.Commons as Commons
import qs.Ui

// Conteúdo do painel do Er0s — o MESMO QML nos dois lugares:
//   - no popup do widget da bar (BarWidget.qml), com os módulos reais do omarchy-shell;
//   - na janela standalone (`jarvis app`), com os shims de app/qs (quickshell ou PySide6).
// Recebe o estado por propriedades e pede ações pelo sinal runRequested.
Item {
  id: panel

  property string serviceState: "off"   // "on" | "off" | "paused"
  property string detailText: ""
  property bool dictating: false
  property bool installed: true
  property string lang: "en"
  property var config: ({})             // language, stt_provider, quick_provider, routing_mode, system_access
  property var history: []              // últimas trocas da conversa (q/a)
  property var mcpTools: []             // servidores MCP de ~/.config/opencode/opencode.json
  property bool marketOpen: false       // vista del mercato MCP (pulsante MERCATO in basso)
  property string pluginDir: ""         // onde está o install.sh (só usado pelo botão Instalar)
  property string fontFamily: Style.font.family

  signal runRequested(string cmd, bool close)
  signal closeRequested()

  readonly property bool isOn: serviceState === "on" || serviceState === "manual"
  readonly property bool wakeOn: serviceState === "on"
  readonly property bool isPaused: serviceState === "paused"
  readonly property bool hasHistory: history !== undefined && history !== null && history.length > 0
  readonly property bool pt: lang.indexOf("pt") === 0
  readonly property bool it: lang.indexOf("it") === 0

  // Optimistic switches: the knob flips on the click itself; the real state
  // (polled) takes over as soon as it changes, or after a timeout if the
  // action failed and nothing changed.
  property string pendingService: ""   // "on" | "off" | ""
  property string pendingWake: ""      // "on" | "off" | ""
  readonly property bool serviceChecked: pendingService !== "" ? pendingService === "on" : isOn
  readonly property bool wakeChecked: pendingWake !== "" ? pendingWake === "on" : wakeOn

  function settle() { pendingService = ""; pendingWake = ""; pendingTimer.stop() }
  onServiceStateChanged: settle()
  Timer { id: pendingTimer; interval: 5000; onTriggered: panel.settle() }

  function toggleService() {
    pendingService = isOn ? "off" : "on"
    pendingTimer.restart()
    run("hey-er0s toggle-notify", false)
  }
  function toggleWake() {
    if (!isOn) return
    pendingWake = wakeOn ? "off" : "on"
    pendingTimer.restart()
    run("hey-er0s wake toggle", false)
  }

  // Values mirror the choices in bin/jarvis_config.py, in the same order.
  readonly property var configOptions: ({
    "language": ["it", "en", "pt-BR"],
    "stt_provider": ["auto", "local", "nemotron", "openai"],
    "quick_provider": ["opencode", "claude", "codex"],
    "routing_mode": ["agent", "assistant", "jev", "local"],
    "system_access": ["ask", "full", "off"]
  })
  function cycleSetting(key) {
    var values = panel.configOptions[key] || []
    if (!values.length) return
    var current = String((panel.config || ({}))[key] || "")
    var next = values[(values.indexOf(current) + 1) % values.length]
    run("hey-er0s config set " + key + " " + next, false)
  }

  focus: true
  Keys.onEscapePressed: function(ev) {
    panel.closeRequested()
    ev.accepted = true
  }

  // --- palette ------------------------------------------------------------
  // Section tints derive from the theme accent so every theme stays coherent:
  // voice = accent, dictation = accent rotated one way, keys = the other way.
  // Achromatic accents (gray themes) get a minimum saturation.
  readonly property color fg: Commons.Color.popups.text
  readonly property color voiceColor: Commons.Color.accent
  readonly property color dictColor: panel.tone(Commons.Color.accent, -0.22)
  readonly property color keysColor: panel.tone(Commons.Color.accent, 0.38)
  readonly property color pausedColor: "#d9a441"
  readonly property color stateColor: dictating ? Commons.Color.urgent : isOn ? Commons.Color.accent : isPaused ? pausedColor : Qt.darker(fg, 1.6)

  function tone(base, shift) {
    var h = base.hslHue < 0 ? 0.08 : base.hslHue
    var s = Math.max(base.hslSaturation, 0.45)
    var l = Math.min(Math.max(base.hslLightness, 0.58), 0.74)
    return Qt.hsla((h + shift + 1) % 1, s, l, 1)
  }

  readonly property int mcpActiveCount: {
    var n = 0
    for (var i = 0; i < mcpTools.length; i++)
      if (mcpTools[i] && mcpTools[i].active) n++
    return n
  }
  function mcpDesc(tool) {
    if (!tool) return ""
    return it ? String(tool.desc_it || "") : pt ? String(tool.desc_pt || "") : String(tool.desc_en || "")
  }
  function mcpExamples(tool) {
    if (!tool) return ""
    return it ? String(tool.examples_it || "") : pt ? String(tool.examples_pt || "") : String(tool.examples_en || "")
  }
  function mcpCategoryLabel(cat) {
    var key = String(cat || "altro")
    var labels = it ? ({ web: "Web", seo: "SEO", sviluppo: "Sviluppo", design: "Design", locale: "Locale", agenti: "Agenti", notizie: "Notizie", sicurezza: "Sicurezza", grafica: "Grafica", altro: "Altro" })
      : pt ? ({ web: "Web", seo: "SEO", sviluppo: "Desenvolvimento", design: "Design", locale: "Local", agenti: "Agentes", notizie: "Notícias", sicurezza: "Segurança", grafica: "Gráficos", altro: "Outro" })
      : ({ web: "Web", seo: "SEO", sviluppo: "Development", design: "Design", locale: "Local", agenti: "Agents", notizie: "News", sicurezza: "Security", grafica: "Graphics", altro: "Other" })
    return labels[key] || key
  }

  // --- strings -----------------------------------------------------------
  readonly property var str: it ? ({
    statusOn: "Attivo — ascolto «hey er0s»", statusPaused: "In pausa", statusOff: "Spento — microfono libero",
    statusManual: "Attivo — solo scorciatoie («hey er0s» spento, mic chiuso)",
    swService: "servizio", swWake: "«hey er0s»",
    keyWake: "accende/spegne solo l'ascolto di «hey er0s»",
    statusDictating: "Sto dettando…",
    notInstalled: "Non installato — premi Installa per configurare il servizio voce",
    chipLang: "LINGUA", chipStt: "STT", chipQuick: "AGENTE", chipDeep: "ROUTING", chipAccess: "ACCESSO",
    historyTitle: "ULTIMI SCAMBI",
    voiceTitle: "CONVERSAZIONE VOCALE",
    intro: "Di' «hey er0s» e parla dopo il saluto: ascolta finché non smetti e apre la finestra della conversazione. Senza parole chiave: decide il modello.",
    rows: [
      ["«apri il progetto X»", "layout di sviluppo: terminali 2×2 + VS Code + Chrome"],
      ["«apri btop / Chrome»", "apre un'app installata"],
      ["«continua da dove eri»", "riprende la stessa sessione dell'agente"],
      ["«quanti container Docker?»", "esegue il comando e risponde col risultato"],
      ["parlare sopra la risposta", "si ferma e ascolta (barge-in)"],
      ["«chiudi» / «basta così»", "chiude la conversazione (lo capisce il modello)"],
      ["«vai a dormire»", "sospende il computer"]
    ],
    dictTitle: "DETTATURA",
    dictReady: "pronto", dictRecording: "registro", dictNeedsOn: "Er0s spento",
    dictIntro: "Da voce a testo: parla e il testo viene trascritto e incollato nella finestra attiva (in cima agli appunti).",
    dictK: "premi, parla, premi di nuovo",
    dictL: "tieni premuto e parla, rilascia per incollare",
    dictOther: "altro tasto", dictOtherAction: "durante la registrazione annulla",
    dictEsc: "durante la revisione usa il testo grezzo",
    dictStart: "Detta ora", dictStop: "Ferma e incolla",
    keysTitle: "SCORCIATOIE",
    keyH: "parla ora, senza «hey er0s»",
    keyDictToggle: "dettatura (interruttore)", keyDictPtt: "dettatura (tieni premuto)",
    keyJ: "chiama Er0s (lo accende se serve)",
    keyWakeToggle: "accende/spegne l'ascolto di «hey er0s»",
    keyClick: "clic", keyClickAction: "apre questo pannello",
    keyRight: "destro", keyRightAction: "pausa 30 min",
    keyConfig: "configurazione nel terminale",
    tipOn: "Accendi", tipOff: "Spegni", tipPause: "Pausa 30 min", tipDictate: "Detta ora",
    tipDictateStop: "Ferma e incolla", tipLogs: "Log (journalctl -f)", tipConfig: "Configurazione",
    settingsTitle: "IMPOSTAZIONI RAPIDE", settingsMeta: "clic per cambiare", pauseLabel: "pausa",
    tipTalk: "Parla ora",
    mcpTitle: "MERCATO MCP",
    mcpMetaActive: "attivi", mcpMetaAvailable: "disponibili",
    mcpEnabled: "attivo", mcpDisabled: "disponibile",
    mcpIntro: "Server MCP configurati in OpenCode: attiva o disattiva con un clic. Le modifiche sono immediate.",
    mcpClickHint: "clic per attivare/disattivare",
    btnMarket: "MERCATO", btnBack: "‹ INDIETRO", mcpBackHint: "torna al pannello",
    btnInstall: "Installa",
    footHint: "icona barra: clic apre il pannello · destro pausa 30 min · medio detta"
  }) : pt ? ({
    statusOn: "Ativo — escutando “hey er0s”", statusPaused: "Pausado", statusOff: "Desligado — microfone livre",
    statusManual: "Ativo — só atalhos (“hey er0s” desligado, mic fechado)",
    swService: "serviço", swWake: "“hey er0s”",
    keyWake: "liga/desliga só a escuta “hey er0s”",
    statusDictating: "Gravando ditado…",
    notInstalled: "Não instalado — clique em Instalar para configurar o serviço de voz",
    chipLang: "IDIOMA", chipStt: "STT", chipQuick: "AGENTE", chipDeep: "ROTEAMENTO", chipAccess: "ACESSO",
    historyTitle: "ÚLTIMAS TROCAS",
    voiceTitle: "CONVERSA POR VOZ",
    intro: "Diga “hey er0s” e fale depois da saudação — ele escuta até você parar e abre a janela da conversa. Não há palavras-chave: o modelo decide.",
    rows: [
      ["“abre o projeto X”", "layout dev: terminais 2×2 + VS Code + Chrome"],
      ["“abre o btop / o Chrome”", "abre um app instalado"],
      ["“continue de onde parou”", "retoma a sessão do agente"],
      ["“quantos containers no Docker?”", "roda o comando e responde o resultado"],
      ["falar por cima da resposta", "ele para e escuta você (barge-in)"],
      ["“fecha a conversa” / “é só isso”", "encerra (o modelo entende)"],
      ["“pode dormir”", "suspende o computador"]
    ],
    dictTitle: "DITADO",
    dictReady: "pronto", dictRecording: "gravando", dictNeedsOn: "Er0s desligado",
    dictIntro: "Speech-to-text: fale e o texto é transcrito e colado na janela ativa (vai pro topo do clipboard).",
    dictK: "aperta, fala, aperta de novo",
    dictL: "segura e fala, solta pra colar",
    dictOther: "outra tecla", dictOtherAction: "durante a gravação, cancela",
    dictEsc: "durante a revisão, usa o texto bruto",
    dictStart: "Ditar agora", dictStop: "Parar e colar",
    keysTitle: "ATALHOS",
    keyH: "falar agora, sem “hey er0s”",
    keyDictToggle: "ditado (toggle)", keyDictPtt: "ditado (push-to-talk)",
    keyJ: "chama o Er0s (liga se necessário)",
    keyWakeToggle: "liga/desliga a escuta de “hey er0s”",
    keyClick: "clique", keyClickAction: "abre este painel",
    keyRight: "direito", keyRightAction: "pausa 30 min",
    keyConfig: "configuração no terminal",
    tipOn: "Ligar", tipOff: "Desligar", tipPause: "Pausar 30 min", tipDictate: "Ditar agora",
    tipDictateStop: "Parar e colar", tipLogs: "Logs (journalctl -f)", tipConfig: "Configuração",
    settingsTitle: "AJUSTES RÁPIDOS", settingsMeta: "clique para mudar", pauseLabel: "pausa",
    tipTalk: "Falar agora",
    mcpTitle: "MERCADO MCP",
    mcpMetaActive: "ativos", mcpMetaAvailable: "disponíveis",
    mcpEnabled: "ativo", mcpDisabled: "disponível",
    mcpIntro: "Servidores MCP configurados no OpenCode: ative ou desative com um clique. As mudanças são imediatas.",
    mcpClickHint: "clique para ativar/desativar",
    btnMarket: "MERCADO", btnBack: "‹ VOLTAR", mcpBackHint: "voltar ao painel",
    btnInstall: "Instalar",
    footHint: "ícone da bar: clique abre o painel · direito pausa 30 min · meio dita"
  }) : ({
    statusOn: "Active — listening for “hey er0s”", statusPaused: "Paused", statusOff: "Off — microphone free",
    statusManual: "Active — hotkeys only (“hey er0s” off, mic closed)",
    swService: "service", swWake: "“hey er0s”",
    keyWake: "toggles just the wake-word listening",
    statusDictating: "Recording dictation…",
    notInstalled: "Not installed — click Install to set up the voice service",
    chipLang: "LANGUAGE", chipStt: "STT", chipQuick: "AGENT", chipDeep: "ROUTING", chipAccess: "ACCESS",
    historyTitle: "LAST EXCHANGES",
    voiceTitle: "VOICE CONVERSATION",
    intro: "Say “hey er0s” and talk after the greeting — it listens until you stop and opens the conversation window. No keywords: the model decides.",
    rows: [
      ["“open project X”", "dev layout: 2×2 terminals + VS Code + Chrome"],
      ["“open btop / Chrome”", "launches an installed app"],
      ["“continue where you stopped”", "continues the same agent session"],
      ["“how many Docker containers?”", "runs the command, answers with the result"],
      ["talk over the answer", "it stops and listens (barge-in)"],
      ["“close it” / “that's all, thanks”", "ends it (the model understands)"],
      ["“go to sleep”", "suspends the computer"]
    ],
    dictTitle: "DICTATION",
    dictReady: "ready", dictRecording: "recording", dictNeedsOn: "Er0s off",
    dictIntro: "Speech-to-text: talk and the text is transcribed and pasted into the active window (top of the clipboard).",
    dictK: "press · talk · press again",
    dictL: "hold to talk, release to paste",
    dictOther: "other key", dictOtherAction: "cancels while recording",
    dictEsc: "during polishing, uses the raw text",
    dictStart: "Dictate now", dictStop: "Stop and paste",
    keysTitle: "KEYBINDINGS",
    keyH: "talk now, no “hey er0s” needed",
    keyDictToggle: "dictation (toggle)", keyDictPtt: "dictation (push-to-talk)",
    keyJ: "calls Er0s (starts it if needed)",
    keyWakeToggle: "toggles “hey er0s” listening",
    keyClick: "click", keyClickAction: "opens this panel",
    keyRight: "right", keyRightAction: "pause 30 min",
    keyConfig: "settings in the terminal",
    tipOn: "Turn on", tipOff: "Turn off", tipPause: "Pause 30 min", tipDictate: "Dictate now",
    tipDictateStop: "Stop and paste", tipLogs: "Logs (journalctl -f)", tipConfig: "Settings",
    settingsTitle: "QUICK SETTINGS", settingsMeta: "click to change", pauseLabel: "pause",
    tipTalk: "Talk now",
    mcpTitle: "MCP MARKETPLACE",
    mcpMetaActive: "active", mcpMetaAvailable: "available",
    mcpEnabled: "active", mcpDisabled: "available",
    mcpIntro: "MCP servers configured in OpenCode: toggle them with one click. Changes apply immediately.",
    mcpClickHint: "click to enable/disable",
    btnMarket: "MARKET", btnBack: "‹ BACK", mcpBackHint: "back to the panel",
    btnInstall: "Install",
    footHint: "bar icon: click opens the panel · right-click pauses 30 min · middle-click dictates"
  })

  readonly property string statusLine: !installed ? str.notInstalled
    : dictating ? str.statusDictating
    : serviceState === "manual" ? str.statusManual
    : isOn ? str.statusOn : isPaused ? str.statusPaused : str.statusOff

  function run(cmd, close) { panel.runRequested(cmd, close) }

  // --- building blocks -----------------------------------------------------

  // Rounded card with a colored rail, a small-caps title and an optional meta
  // label on the right. Children go into the body column.
  component SectionCard: Rectangle {
    id: sc
    property string title: ""
    property string meta: ""
    property color metaColor: Qt.darker(panel.fg, 1.5)
    property color tint: Commons.Color.accent
    property int pad: Style.space(12)
    property int bodySpacing: Style.space(6)
    default property alias body: bodyCol.data

    radius: Style.cornerRadius + 4
    color: Util.alpha(panel.fg, 0.03)
    border.width: 1
    border.color: Util.alpha(sc.tint, 0.22)
    implicitHeight: bodyCol.y + bodyCol.implicitHeight + pad

    Rectangle {
      x: 0; y: sc.pad + Style.space(2)
      width: Style.space(3); height: header.implicitHeight - Style.space(4)
      radius: 2
      color: sc.tint
    }

    Item {
      id: header
      x: sc.pad; y: sc.pad
      width: sc.width - sc.pad * 2
      implicitHeight: Math.max(titleText.implicitHeight, metaText.implicitHeight)
      Text {
        id: titleText
        textFormat: Text.PlainText
        anchors.left: parent.left
        anchors.verticalCenter: parent.verticalCenter
        width: Math.max(0, parent.width - (metaText.visible ? metaText.implicitWidth + Style.space(12) : 0))
        elide: Text.ElideRight
        text: sc.title
        color: sc.tint
        font.family: panel.fontFamily
        font.pixelSize: Style.font.caption
        font.letterSpacing: 1
        font.bold: true
      }
      Text {
        id: metaText
        textFormat: Text.PlainText
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        text: sc.meta
        visible: sc.meta !== ""
        color: sc.metaColor
        font.family: panel.fontFamily
        font.pixelSize: Style.font.caption
        font.letterSpacing: 1
      }
    }

    Column {
      id: bodyCol
      x: sc.pad
      y: header.y + header.implicitHeight + Style.space(8)
      width: sc.width - sc.pad * 2
      spacing: sc.bodySpacing
    }
  }

  // Switch do painel: estado ligado bem evidente — trilho preenchido com a cor
  // de destaque, knob claro e um halo suave; desligado fica apagado.
  component PanelSwitch: Item {
    id: sw
    property bool checked: false
    property color accent: Commons.Color.accent
    signal toggled()

    readonly property int trackH: Style.space(22)
    readonly property int trackW: Math.round(trackH * 1.9)
    readonly property int knobSize: Math.round(trackH * 0.72)
    readonly property int knobInset: Math.round((trackH - knobSize) / 2)

    implicitWidth: trackW + Style.space(8)
    implicitHeight: trackH + Style.space(8)

    // halo (dois anéis de alpha decrescente — brilho sem shader)
    Rectangle {
      anchors.centerIn: parent
      width: sw.trackW + Style.space(8); height: sw.trackH + Style.space(8)
      radius: height / 2
      color: Util.alpha(sw.accent, 0.14)
      opacity: sw.checked ? 1.0 : 0.0
      Behavior on opacity { NumberAnimation { duration: Style.duration(160) } }
    }
    Rectangle {
      anchors.centerIn: parent
      width: sw.trackW + Style.space(4); height: sw.trackH + Style.space(4)
      radius: height / 2
      color: Util.alpha(sw.accent, 0.22)
      opacity: sw.checked ? 1.0 : 0.0
      Behavior on opacity { NumberAnimation { duration: Style.duration(160) } }
    }

    Rectangle {
      id: track
      anchors.centerIn: parent
      width: sw.trackW; height: sw.trackH
      radius: height / 2
      color: sw.checked ? Util.alpha(sw.accent, 0.85) : Util.alpha(panel.fg, 0.10)
      border.width: 1
      border.color: sw.checked ? Qt.lighter(sw.accent, 1.25) : Util.alpha(panel.fg, 0.35)
      Behavior on color { ColorAnimation { duration: Style.duration(160) } }
      Behavior on border.color { ColorAnimation { duration: Style.duration(160) } }

      Rectangle {
        width: sw.knobSize; height: sw.knobSize; radius: sw.knobSize / 2
        anchors.verticalCenter: parent.verticalCenter
        x: sw.checked ? track.width - width - sw.knobInset : sw.knobInset
        color: sw.checked ? Qt.lighter(sw.accent, 1.6) : Qt.darker(panel.fg, 1.5)
        Behavior on x { NumberAnimation { duration: Style.duration(140); easing.type: Easing.OutCubic } }
        Behavior on color { ColorAnimation { duration: Style.duration(160) } }
      }
    }

    MouseArea {
      anchors.fill: parent
      cursorShape: Qt.PointingHandCursor
      onClicked: sw.toggled()
    }
  }

  // Keyboard key as a small bordered cap.
  component KeyCap: Rectangle {
    id: cap
    property string label: ""
    property color tint: panel.keysColor
    implicitWidth: capText.implicitWidth + Style.space(12)
    implicitHeight: capText.implicitHeight + Style.space(5)
    radius: Style.cornerRadius > 0 ? Math.max(3, Style.cornerRadius - 2) : 0
    color: Util.alpha(cap.tint, 0.10)
    border.width: 1
    border.color: Util.alpha(cap.tint, 0.5)
    Text {
      id: capText
      textFormat: Text.PlainText
      anchors.centerIn: parent
      text: cap.label
      color: cap.tint
      font.family: panel.fontFamily
      font.pixelSize: Style.font.caption
      font.bold: true
    }
  }

  // KeyCap + explanation, caps aligned in a fixed-width column.
  component KeyRow: Row {
    id: keyRow
    property string key: ""
    property string action: ""
    property color tint: panel.keysColor
    property int keyWidth: Style.space(100)
    spacing: Style.space(8)
    Item {
      width: keyRow.keyWidth
      height: capItem.implicitHeight
      KeyCap { id: capItem; label: keyRow.key; tint: keyRow.tint }
    }
    Text {
      textFormat: Text.PlainText
      anchors.verticalCenter: parent.verticalCenter
      width: keyRow.width - keyRow.keyWidth - keyRow.spacing
      text: keyRow.action
      color: panel.fg
      opacity: 0.85
      font.family: panel.fontFamily
      font.pixelSize: Style.font.bodySmall
      elide: Text.ElideRight
    }
  }

  // Spoken phrase (tinted) → what happens.
  component VoiceRow: Row {
    id: voiceRow
    property string phrase: ""
    property string action: ""
    property int phraseWidth: Style.space(290)
    spacing: Style.space(10)
    Text {
      textFormat: Text.PlainText
      text: voiceRow.phrase
      width: voiceRow.phraseWidth
      elide: Text.ElideRight
      color: panel.voiceColor
      font.family: panel.fontFamily
      font.pixelSize: Style.font.bodySmall
    }
    Text {
      textFormat: Text.PlainText
      text: voiceRow.action
      width: voiceRow.width - voiceRow.phraseWidth - voiceRow.spacing
      elide: Text.ElideRight
      color: panel.fg
      opacity: 0.85
      font.family: panel.fontFamily
      font.pixelSize: Style.font.bodySmall
    }
  }

  // "LABEL value" chip for the config strip. Clicking cycles the setting.
  component Chip: Rectangle {
    id: chip
    property string label: ""
    property string value: ""
    property color tint: panel.fg
    visible: value !== ""
    signal clicked()
    implicitWidth: chipRow.implicitWidth + Style.space(14)
    implicitHeight: chipRow.implicitHeight + Style.space(6)
    radius: Style.cornerRadius > 0 ? height / 2 : 0
    color: chipMouse.containsMouse ? Util.alpha(panel.fg, 0.10) : Util.alpha(panel.fg, 0.04)
    border.width: 1
    border.color: chipMouse.containsMouse ? Util.alpha(panel.fg, 0.35) : Util.alpha(panel.fg, 0.10)
    MouseArea {
      id: chipMouse
      anchors.fill: parent
      hoverEnabled: true
      cursorShape: Qt.PointingHandCursor
      onClicked: chip.clicked()
    }
    Row {
      id: chipRow
      anchors.centerIn: parent
      spacing: Style.space(6)
      Text {
        textFormat: Text.PlainText
        text: chip.label
        color: Qt.darker(panel.fg, 1.5)
        font.family: panel.fontFamily
        font.pixelSize: Style.font.caption
        font.letterSpacing: 1
      }
      Text {
        textFormat: Text.PlainText
        text: chip.value
        color: chip.tint
        font.family: panel.fontFamily
        font.pixelSize: Style.font.caption
        font.bold: true
      }
    }
  }

  component FooterAction: PanelActionButton {
    foreground: panel.fg
    fontFamily: panel.fontFamily
    fontSize: Style.font.iconLarge
    size: Style.space(34)
    bordered: true
  }

  // --- layout ----------------------------------------------------------------

  readonly property int contentW: Style.space(700)
  readonly property int colGap: Style.space(10)
  readonly property int colW: Math.floor((contentW - colGap) / 2)

  implicitWidth: contentW
  implicitHeight: content.implicitHeight

  Column {
    id: content
    width: panel.contentW
    spacing: Style.space(12)

    // ---- Hero: icon, name, state; on/off switch (or Install) on the right.
    Item {
      width: parent.width
      height: heroLabels.implicitHeight + Style.space(6)
      visible: !panel.marketOpen

      Text {
        id: heroIcon
        anchors.left: parent.left
        anchors.verticalCenter: parent.verticalCenter
        text: panel.dictating ? "󰍬" : panel.isOn ? "󰧑" : panel.isPaused ? "󱍎" : "󱍄"
        color: panel.stateColor
        font.family: panel.fontFamily
        font.pixelSize: Style.font.displayLarge + Style.space(10)
      }

      Column {
        id: heroLabels
        anchors.left: heroIcon.right
        anchors.leftMargin: Style.space(14)
        anchors.right: heroTrailing.left
        anchors.rightMargin: Style.space(12)
        anchors.verticalCenter: parent.verticalCenter
        spacing: Style.space(3)

        Text {
          text: "Er0s"
          color: panel.fg
          font.family: panel.fontFamily
          font.pixelSize: Style.font.heading
          font.bold: true
        }
        Row {
          spacing: Style.space(7)
          width: parent.width
          Rectangle {
            id: stateDot
            width: Style.space(8); height: width; radius: width / 2
            anchors.verticalCenter: parent.verticalCenter
            color: panel.stateColor
            opacity: panel.isOn || panel.isPaused || panel.dictating ? 1.0 : 0.45
            SequentialAnimation on opacity {
              running: panel.dictating
              loops: Animation.Infinite
              NumberAnimation { to: 0.25; duration: Style.duration(450) }
              NumberAnimation { to: 1.0; duration: Style.duration(450) }
            }
          }
          Text {
            textFormat: Text.PlainText
            width: parent.width - stateDot.width - parent.spacing
            text: panel.statusLine + (panel.detailText !== "" && !panel.dictating ? "  ·  " + panel.detailText : "")
            elide: Text.ElideRight
            color: panel.fg
            opacity: 0.85
            font.family: panel.fontFamily
            font.pixelSize: Style.font.bodySmall
          }
        }
      }

      Item {
        id: heroTrailing
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        width: panel.installed ? heroSwitch.implicitWidth : installBtn.implicitWidth
        height: panel.installed ? heroSwitch.implicitHeight : installBtn.implicitHeight

        Column {
          id: heroSwitch
          visible: panel.installed
          spacing: Style.space(4)

          Row {
            anchors.right: parent.right
            spacing: Style.space(8)
            Text {
              anchors.verticalCenter: parent.verticalCenter
              text: panel.str.swService
              color: Qt.darker(panel.fg, 1.5)
              font.family: panel.fontFamily
              font.pixelSize: Style.font.caption
              font.letterSpacing: 1
            }
            PanelSwitch {
              checked: panel.serviceChecked
              accent: Commons.Color.accent
              onToggled: panel.toggleService()
            }
          }
          Row {
            anchors.right: parent.right
            spacing: Style.space(8)
            opacity: panel.isOn ? 1.0 : 0.4
            Text {
              anchors.verticalCenter: parent.verticalCenter
              text: panel.str.swWake
              color: Qt.darker(panel.fg, 1.5)
              font.family: panel.fontFamily
              font.pixelSize: Style.font.caption
              font.letterSpacing: 1
            }
            PanelSwitch {
              checked: panel.wakeChecked
              accent: Commons.Color.accent
              onToggled: panel.toggleWake()
            }
          }
        }
        Button {
          id: installBtn
          visible: !panel.installed && panel.pluginDir !== ""
          text: panel.str.btnInstall
          bordered: true
          foreground: panel.fg
          fontFamily: panel.fontFamily
          onClicked: panel.run("xdg-terminal-exec bash '" + panel.pluginDir.replace(/'/g, "'\\''") + "/install.sh'", true)
        }
      }
    }

    // ---- Quick settings: what Er0s is running with; click a chip to cycle.
    SectionCard {
      visible: !panel.marketOpen && panel.installed
      width: parent.width
      title: panel.str.settingsTitle
      meta: panel.str.settingsMeta
      tint: panel.keysColor
      Flow {
        width: parent.width
        spacing: Style.space(6)
        Chip { objectName: "chipLanguage"; label: panel.str.chipLang;  value: panel.config.language || "";        tint: panel.fg;        onClicked: panel.cycleSetting("language") }
        Chip { objectName: "chipStt";      label: panel.str.chipStt;   value: panel.config.stt_provider || "";    tint: panel.dictColor; onClicked: panel.cycleSetting("stt_provider") }
        Chip { objectName: "chipQuick";    label: panel.str.chipQuick; value: panel.config.quick_provider || "";  tint: panel.voiceColor; onClicked: panel.cycleSetting("quick_provider") }
        Chip { objectName: "chipRouting";  label: panel.str.chipDeep;  value: panel.config.routing_mode || "";    tint: panel.keysColor; onClicked: panel.cycleSetting("routing_mode") }
        // machine access mode: "full" is the only one without a consent step, so it stands out
        Chip { objectName: "chipAccess";   label: panel.str.chipAccess; value: panel.config.system_access || "";
               tint: panel.config.system_access === "full" ? Commons.Color.urgent : panel.fg;
               onClicked: panel.cycleSetting("system_access") }
      }
    }

    // ---- MCP marketplace: every server in ~/.config/opencode/opencode.json
    // with its state; a toggle rewrites the config and OpenCode reloads live.
    SectionCard {
      id: mcpCard
      objectName: "mcpCard"
      visible: panel.marketOpen && panel.installed && panel.mcpTools.length > 0
      width: parent.width
      title: panel.str.mcpTitle
      meta: panel.str.mcpClickHint
      tint: panel.voiceColor

      Row {
        width: parent.width
        spacing: Style.space(10)
        Button {
          text: panel.str.btnBack
          bordered: true
          foreground: panel.fg
          fontFamily: panel.fontFamily
          fontSize: Style.font.caption
          onClicked: panel.marketOpen = false
        }
        Text {
          textFormat: Text.PlainText
          anchors.verticalCenter: parent.verticalCenter
          text: panel.mcpActiveCount + " " + panel.str.mcpMetaActive + " · " + (panel.mcpTools.length - panel.mcpActiveCount) + " " + panel.str.mcpMetaAvailable
          color: panel.fg
          opacity: 0.85
          font.family: panel.fontFamily
          font.pixelSize: Style.font.caption
        }
      }

      Text {
        textFormat: Text.PlainText
        width: parent.width
        text: panel.str.mcpIntro
        wrapMode: Text.WordWrap
        color: panel.fg
        opacity: 0.8
        font.family: panel.fontFamily
        font.pixelSize: Style.font.bodySmall
        lineHeight: 1.2
        bottomPadding: Style.space(2)
      }

      // Due colonne: tutti i server in una sola schermata, niente scorrimento.
      Grid {
        id: mcpGrid
        width: parent.width
        columns: 2
        columnSpacing: Style.space(10)
        rowSpacing: Style.space(8)

        Repeater {
          model: panel.mcpTools
          delegate: Rectangle {
            objectName: "mcpRow-" + String(modelData.name || "")
            width: Math.floor((mcpGrid.width - mcpGrid.columnSpacing) / 2)
            implicitHeight: rowCol.implicitHeight + Style.space(10)
            radius: Style.cornerRadius
            color: Util.alpha(panel.fg, 0.02)
            border.width: 1
            border.color: Util.alpha(modelData.active ? Commons.Color.accent : panel.fg, modelData.active ? 0.34 : 0.12)

            Row {
              id: rowCol
              anchors.left: parent.left
              anchors.right: parent.right
              anchors.verticalCenter: parent.verticalCenter
              anchors.leftMargin: Style.space(10)
              anchors.rightMargin: Style.space(10)
              spacing: Style.space(8)

              Rectangle {
                width: Style.space(8)
                height: width
                radius: width / 2
                anchors.top: parent.top
                anchors.topMargin: Style.space(5)
                color: modelData.active ? Commons.Color.accent : Qt.darker(panel.fg, 1.8)
              }

              Column {
                width: parent.width - toggleCol.width - parent.spacing * 2 - Style.space(8)
                spacing: Style.space(2)

                Row {
                  spacing: Style.space(8)
                  Text {
                    textFormat: Text.PlainText
                    text: String(modelData.title || modelData.name || "")
                    color: panel.fg
                    font.family: panel.fontFamily
                    font.pixelSize: Style.font.bodySmall
                    font.bold: true
                  }
                  Text {
                    textFormat: Text.PlainText
                    anchors.verticalCenter: parent.verticalCenter
                    text: panel.mcpCategoryLabel(modelData.category)
                    color: Qt.darker(panel.fg, 1.5)
                    font.family: panel.fontFamily
                    font.pixelSize: Style.font.caption
                    font.letterSpacing: 1
                  }
                }
                Text {
                  textFormat: Text.PlainText
                  width: parent.width
                  text: panel.mcpDesc(modelData)
                  wrapMode: Text.WordWrap
                  maximumLineCount: 2
                  elide: Text.ElideRight
                  color: panel.fg
                  opacity: 0.78
                  font.family: panel.fontFamily
                  font.pixelSize: Style.font.bodySmall
                  lineHeight: 1.15
                }
                Text {
                  textFormat: Text.PlainText
                  visible: panel.mcpExamples(modelData) !== ""
                  width: parent.width
                  elide: Text.ElideRight
                  text: panel.mcpExamples(modelData)
                  color: panel.voiceColor
                  opacity: 0.7
                  font.family: panel.fontFamily
                  font.pixelSize: Style.font.caption
                }
              }

              Column {
                id: toggleCol
                spacing: Style.space(2)
                anchors.verticalCenter: parent.verticalCenter

                Text {
                  textFormat: Text.PlainText
                  anchors.horizontalCenter: parent.horizontalCenter
                  text: modelData.active ? panel.str.mcpEnabled : panel.str.mcpDisabled
                  color: modelData.active ? Commons.Color.accent : Qt.darker(panel.fg, 1.5)
                  font.family: panel.fontFamily
                  font.pixelSize: Style.font.caption
                  font.letterSpacing: 1
                }
                PanelSwitch {
                  objectName: "mcpToggle-" + String(modelData.name || "")
                  anchors.horizontalCenter: parent.horizontalCenter
                  checked: !!modelData.active
                  accent: Commons.Color.accent
                  onToggled: panel.run("hey-er0s mcp toggle " + String(modelData.name), false)
                }
              }
            }
          }
        }
      }
    }

    // ---- Last exchanges: what was said recently (jarvis-state.json).
    SectionCard {
      id: historyCard
      objectName: "historyCard"
      visible: !panel.marketOpen && panel.installed && panel.hasHistory
      width: parent.width
      title: panel.str.historyTitle
      tint: panel.voiceColor
      Column {
        width: parent.width
        spacing: Style.space(8)
        Repeater {
          model: panel.history
          delegate: Column {
            width: parent.width
            spacing: Style.space(2)
            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: "› " + String(modelData.q || "")
              color: panel.voiceColor
              font.family: panel.fontFamily
              font.pixelSize: Style.font.bodySmall
              maximumLineCount: 2
              elide: Text.ElideRight
              wrapMode: Text.Wrap
            }
            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: String(modelData.a || "")
              color: panel.fg
              opacity: 0.85
              font.family: panel.fontFamily
              font.pixelSize: Style.font.bodySmall
              maximumLineCount: 3
              elide: Text.ElideRight
              wrapMode: Text.Wrap
            }
          }
        }
      }
    }

    // ---- Voice conversation guide.
    SectionCard {
      width: parent.width
      title: panel.str.voiceTitle
      tint: panel.voiceColor
      meta: "“hey er0s”"
      metaColor: panel.voiceColor
      visible: !panel.marketOpen

      Text {
        textFormat: Text.PlainText
        width: parent.width
        text: panel.str.intro
        wrapMode: Text.WordWrap
        color: panel.fg
        opacity: 0.8
        font.family: panel.fontFamily
        font.pixelSize: Style.font.bodySmall
        lineHeight: 1.2
        bottomPadding: Style.space(4)
      }
      Repeater {
        model: panel.str.rows
        VoiceRow { width: parent.width; phrase: modelData[0]; action: modelData[1] }
      }
    }

    // ---- Dictation + keybindings, side by side.
    Row {
      width: parent.width
      spacing: panel.colGap
      visible: !panel.marketOpen

      SectionCard {
        id: dictCard
        width: panel.colW
        height: Math.max(dictCard.implicitHeight, keysCard.implicitHeight)
        title: panel.str.dictTitle
        tint: panel.dictColor
        meta: panel.dictating ? "● " + panel.str.dictRecording : panel.isOn ? panel.str.dictReady : panel.str.dictNeedsOn
        metaColor: panel.dictating ? Commons.Color.urgent : panel.isOn ? panel.dictColor : Qt.darker(panel.fg, 1.5)

        Text {
          textFormat: Text.PlainText
          width: parent.width
          text: panel.str.dictIntro
          wrapMode: Text.WordWrap
          color: panel.fg
          opacity: 0.8
          font.family: panel.fontFamily
          font.pixelSize: Style.font.bodySmall
          lineHeight: 1.2
          bottomPadding: Style.space(4)
        }
        KeyRow { width: parent.width; key: "Ctrl+Shift+K"; action: panel.str.dictK; tint: panel.dictColor }
        KeyRow { width: parent.width; key: "Ctrl+Shift+L"; action: panel.str.dictL; tint: panel.dictColor }
        KeyRow { width: parent.width; key: panel.str.dictOther; action: panel.str.dictOtherAction; tint: Qt.darker(panel.fg, 1.3) }
        KeyRow { width: parent.width; key: "Esc"; action: panel.str.dictEsc; tint: panel.dictColor }

        Item { width: 1; height: Style.space(4) }

        Button {
          text: panel.dictating ? panel.str.dictStop : panel.str.dictStart
          iconText: panel.dictating ? "󰓛" : "󰍬"
          bordered: true
          selected: panel.dictating
          enabled: panel.isOn
          opacity: enabled ? 1.0 : 0.45
          foreground: panel.dictating ? Commons.Color.urgent : panel.dictColor
          accent: panel.dictating ? Commons.Color.urgent : panel.dictColor
          fontFamily: panel.fontFamily
          fontSize: Style.font.bodySmall
          onClicked: if (panel.isOn) panel.run("hey-er0s dictate toggle", false)
        }
      }

      SectionCard {
        id: keysCard
        width: panel.colW
        height: Math.max(dictCard.implicitHeight, keysCard.implicitHeight)
        title: panel.str.keysTitle
        tint: panel.keysColor

        KeyRow { width: parent.width; key: "Ctrl+Shift+H"; action: panel.str.keyH }
        KeyRow { width: parent.width; key: "Ctrl+Shift+J"; action: panel.str.keyJ }
        KeyRow { width: parent.width; key: "Ctrl+Alt+Shift+J"; action: panel.str.keyWakeToggle }
        KeyRow { width: parent.width; key: "Ctrl+Shift+K"; action: panel.str.keyDictToggle; tint: panel.dictColor }
        KeyRow { width: parent.width; key: "Ctrl+Shift+L"; action: panel.str.keyDictPtt; tint: panel.dictColor }
        KeyRow { width: parent.width; key: panel.str.keyClick; action: panel.str.keyClickAction; tint: Qt.darker(panel.fg, 1.3) }
        KeyRow { width: parent.width; key: panel.str.keyRight; action: panel.str.keyRightAction; tint: Qt.darker(panel.fg, 1.3) }
        KeyRow { width: parent.width; key: "hey-er0s wake"; action: panel.str.keyWake; tint: Qt.darker(panel.fg, 1.3) }
        KeyRow { width: parent.width; key: "hey-er0s config"; action: panel.str.keyConfig; tint: Qt.darker(panel.fg, 1.3) }
      }
    }

    PanelSeparator { foreground: panel.fg; visible: !panel.marketOpen && panel.installed }

    // ---- Footer: icon actions centered, hint below.
    Column {
      visible: !panel.marketOpen && panel.installed
      width: parent.width
      spacing: Style.space(8)

      Row {
        visible: panel.isOn
        anchors.horizontalCenter: parent.horizontalCenter
        spacing: Style.space(8)
        Text {
          anchors.verticalCenter: parent.verticalCenter
          text: panel.str.pauseLabel
          color: Qt.darker(panel.fg, 1.5)
          font.family: panel.fontFamily
          font.pixelSize: Style.font.caption
          font.letterSpacing: 1
        }
        Repeater {
          model: [["15m", "pause15"], ["30m", "pause30"], ["1h", "pause60"]]
          delegate: Button {
            objectName: modelData[1]
            text: modelData[0]
            bordered: true
            foreground: panel.pausedColor
            fontFamily: panel.fontFamily
            fontSize: Style.font.bodySmall
            onClicked: panel.run("hey-er0s pause " + modelData[0], true)
          }
        }
      }

      Row {
        anchors.horizontalCenter: parent.horizontalCenter
        spacing: Style.space(10)

        FooterAction {
          iconText: "󰐥"
          hoverColor: panel.isOn ? Commons.Color.urgent : Commons.Color.accent
          tooltipText: panel.isOn ? panel.str.tipOff : panel.str.tipOn
          onClicked: panel.toggleService()
        }
        FooterAction {
          objectName: "talkButton"
          iconText: "󰧑"
          hoverColor: panel.voiceColor
          tooltipText: panel.str.tipTalk
          onClicked: panel.run("hey-er0s talk", true)
        }
        FooterAction {
          iconText: "󰏤"
          visible: panel.isOn
          hoverColor: panel.pausedColor
          tooltipText: panel.str.tipPause
          onClicked: panel.run("hey-er0s pause 30m", true)
        }
        FooterAction {
          iconText: panel.dictating ? "󰓛" : "󰍬"
          enabled: panel.isOn
          opacity: enabled ? 1.0 : 0.4
          hoverColor: panel.dictating ? Commons.Color.urgent : panel.dictColor
          tooltipText: panel.dictating ? panel.str.tipDictateStop : panel.str.tipDictate
          onClicked: if (panel.isOn) panel.run("hey-er0s dictate toggle", false)
        }
        FooterAction {
          iconText: "󰈙"
          tooltipText: panel.str.tipLogs
          onClicked: panel.run("xdg-terminal-exec hey-er0s log", true)
        }
        FooterAction {
          iconText: "󰒓"
          hoverColor: panel.keysColor
          tooltipText: panel.str.tipConfig
          onClicked: panel.run("hey-er0s config", true)
        }
        Button {
          objectName: "btnMarket"
          text: panel.str.btnMarket
          bordered: true
          foreground: panel.fg
          fontFamily: panel.fontFamily
          fontSize: Style.font.caption
          anchors.verticalCenter: parent.verticalCenter
          onClicked: panel.marketOpen = true
        }
      }

      Text {
        textFormat: Text.PlainText
        anchors.horizontalCenter: parent.horizontalCenter
        text: panel.str.footHint
        color: Qt.darker(panel.fg, 1.7)
        font.family: panel.fontFamily
        font.pixelSize: Style.font.caption
      }
    }
  }
}
