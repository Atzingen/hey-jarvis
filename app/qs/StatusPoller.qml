import QtQuick
import Quickshell.Io

// Estado do Er0s pro painel (compartilhado entre o widget da bar e a janela
// standalone rodando em quickshell): estado do serviço via `jarvis status`,
// marcador de ditado em curso, e as chaves de config mostradas como chips.
Item {
  id: poller

  property string serviceState: "off"   // "on" | "off" | "paused"
  property string detailText: ""
  property bool dictating: false
  property bool installed: true
  property bool popupOpen: false
  property string lang: "en"
  property var config: ({})
  property var history: []              // últimas trocas da conversa (q/a)
  property var mcpTools: []             // servidores MCP (hey-er0s mcp json)
  property var models: []               // catálogo de modelos (hey-er0s models json)

  readonly property bool fastPoll: popupOpen || dictating || serviceState === "on" || serviceState === "manual"

  function probeNow() { if (!probeProc.running) probeProc.running = true }
  function refreshStatus() { if (poller.installed && !statusProc.running) statusProc.running = true }
  // Right after an action (toggle, pause, config…): re-read state and config as
  // soon as systemd had time to apply it, instead of waiting for the next tick.
  function refreshSoon() { refreshTimer.restart() }

  Timer {
    id: refreshTimer
    interval: 600
    onTriggered: { poller.refreshStatus(); poller.probeNow() }
  }

  function applyStatus(raw) {
    var lines = String(raw).trim().split("\n")
    poller.dictating = lines.indexOf("DICTATING") >= 0
    var data
    try { data = JSON.parse(lines[0]) } catch (e) { return }
    serviceState = data.alt === "on" ? "on" : data.alt === "manual" ? "manual" : data.alt === "paused" ? "paused" : "off"
    // 2nd tooltip line of the CLI carries the useful detail ("desde <ts>", "volta em Xmin").
    var tip = String(data.tooltip || "").split("\\n")
    if (tip.length < 2) tip = String(data.tooltip || "").split("\n")
    var detail = tip.length > 1 ? tip.slice(1).join(" · ")
      : (tip[0] || "").indexOf("(") >= 0 ? tip[0].replace(/^[^(]*/, "") : ""
    // systemd timestamps ("Sun 2026-08-30 15:55:40 -03") → just the time.
    detailText = detail.replace(/\w{3} \d{4}-\d{2}-\d{2} (\d{2}:\d{2}):\d{2}(?: [-+]\d{2,4}| \w+)?/, "$1")
  }

  // `jarvis` on PATH == voice service installed. Also reads the config keys
  // shown as chips (language first — it drives every text of the panel).
  Process {
    id: probeProc
    command: ["bash", "-c",
      "command -v hey-er0s >/dev/null || { echo missing; exit 0; }; echo installed; " +
      "for k in language stt_provider quick_provider routing_mode system_access " +
      "voice voice_length_scale address greeting opencode_model claude_quick_model " +
      "codex_model opencode_fallback_model; do printf '%s=%s\\n' \"$k\" \"$(hey-er0s config get \"$k\" 2>/dev/null)\"; done; " +
      "echo '#history'; hey-er0s history 2 2>/dev/null || true; " +
      "echo '#mcp'; hey-er0s mcp json 2>/dev/null || echo '[]'; " +
      "echo '#models'; hey-er0s models json 2>/dev/null || echo '[]'"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        var lines = String(text).trim().split("\n")
        poller.installed = lines[0] === "installed"
        if (!poller.installed) return
        var cfg = {}
        var hist = []
        var mcp = []
        var models = []
        var mode = ""
        for (var i = 1; i < lines.length; i++) {
          if (lines[i] === "#history") { mode = "history"; continue }
          if (lines[i] === "#mcp") { mode = "mcp"; continue }
          if (lines[i] === "#models") { mode = "models"; continue }
          if (mode === "history") {
            try { hist.push(JSON.parse(lines[i])) } catch (e) {}
            continue
          }
          if (mode === "mcp") {
            try {
              var parsed = JSON.parse(lines[i])
              if (Array.isArray(parsed)) mcp = parsed
            } catch (e) {}
            continue
          }
          if (mode === "models") {
            try {
              var parsed = JSON.parse(lines[i])
              if (Array.isArray(parsed)) models = parsed
            } catch (e) {}
            continue
          }
          var eq = lines[i].indexOf("=")
          if (eq > 0) cfg[lines[i].substring(0, eq)] = lines[i].substring(eq + 1).trim()
        }
        poller.config = cfg
        poller.history = hist
        poller.mcpTools = mcp
        poller.models = models
        if (cfg.language) poller.lang = cfg.language
      }
    }
  }

  // Service state (JSON from the CLI) + whether a dictation is being recorded
  // (the runtime marker jarvis_dictate.py keeps while the mic is open).
  Process {
    id: statusProc
    command: ["bash", "-c", "hey-er0s status 2>/dev/null; test -f \"${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/jarvis-dictating\" && echo DICTATING"]
    stdout: StdioCollector { waitForEnd: true; onStreamFinished: poller.applyStatus(text) }
  }

  Timer {
    id: pollTimer
    interval: poller.fastPoll ? 2000 : 10000
    running: true
    repeat: true
    triggeredOnStart: true
    onTriggered: poller.refreshStatus()
  }

  onFastPollChanged: pollTimer.restart()

  // Config rarely changes: probe on start, then every 30 s (and on demand).
  Timer {
    interval: 120000
    running: true
    repeat: true
    triggeredOnStart: true
    onTriggered: poller.probeNow()
  }
}
