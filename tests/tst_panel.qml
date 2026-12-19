import QtQuick
import QtTest
import "../app/qs"

TestCase {
  name: "Panel"
  when: windowShown
  width: 760
  height: 900

  PanelContent {
    id: panel
    anchors.fill: parent
    installed: true
    serviceState: "on"
    lang: "it"
    config: ({
      language: "it",
      stt_provider: "auto",
      quick_provider: "opencode",
      routing_mode: "agent",
      system_access: "ask"
    })
  }

  QtObject {
    id: rec
    property string cmd: ""
    property bool close: false
    property int count: 0
  }
  Connections {
    target: panel
    function onRunRequested(cmd, close) {
      rec.cmd = cmd
      rec.close = close
      rec.count++
    }
  }
  SignalSpy { id: closeSpy; target: panel; signalName: "closeRequested" }

  function init() {
    rec.cmd = ""
    rec.close = false
    rec.count = 0
    closeSpy.clear()
    panel.forceActiveFocus()
  }

  function test_escape_closes_panel() {
    keyClick(Qt.Key_Escape)
    compare(closeSpy.count, 1)
  }

  function test_switches_emit_expected_commands() {
    panel.toggleService()
    compare(rec.count, 1)
    compare(rec.cmd, "hey-er0s toggle-notify")
    compare(rec.close, false)

    init()
    panel.toggleWake()
    compare(rec.cmd, "hey-er0s wake toggle")
  }

  function test_config_chip_cycles_values() {
    var chip = findChild(panel, "chipLanguage")
    verify(chip !== null)
    chip.clicked()
    compare(rec.cmd, "hey-er0s config set language en")
    compare(rec.close, false)

    panel.config = ({
      language: "en",
      stt_provider: "auto",
      quick_provider: "opencode",
      routing_mode: "agent",
      system_access: "ask"
    })
    init()
    chip.clicked()
    compare(rec.cmd, "hey-er0s config set language pt-BR")

    panel.config = ({
      language: "pt-BR",
      stt_provider: "auto",
      quick_provider: "opencode",
      routing_mode: "agent",
      system_access: "ask"
    })
    init()
    chip.clicked()
    compare(rec.cmd, "hey-er0s config set language it")
  }

  function test_pause_presets_emit_pause_and_close() {
    for (var i = 0; i < 3; i++) {
      var pair = [["pause15", "15m"], ["pause30", "30m"], ["pause60", "1h"]][i]
      var btn = findChild(panel, pair[0])
      verify(btn !== null)
      init()
      btn.clicked()
      compare(rec.cmd, "hey-er0s pause " + pair[1])
      compare(rec.close, true)
    }
  }

  function test_talk_button_starts_conversation() {
    var talk = findChild(panel, "talkButton")
    verify(talk !== null)
    talk.clicked()
    compare(rec.cmd, "hey-er0s talk")
    compare(rec.close, true)
  }

  function test_history_card_shows_last_exchanges() {
    compare(panel.hasHistory, false)
    panel.history = [{ q: "quanti container?", a: "tre" }]
    compare(panel.hasHistory, true)
    panel.history = []
    compare(panel.hasHistory, false)
  }

  function test_mcp_tools_toggle_emits_command() {
    compare(panel.mcpTools.length, 0)
    compare(findChild(panel, "mcpCard").visible, false)
    panel.mcpTools = [
      { name: "gsc", title: "Google Search Console", category: "seo", active: true,
        desc_it: "Search Console", examples_it: "list_properties" },
      { name: "fetch", title: "Fetch", category: "web", active: false,
        desc_it: "Pagina web in Markdown", examples_it: "fetch" }
    ]
    wait(30)
    compare(panel.mcpActiveCount, 1)
    compare(findChild(panel, "mcpCard").visible, false)
    var toggle = findChild(panel, "mcpToggle-fetch")
    verify(toggle !== null)
    // il mercato si apre con il pulsante in fondo
    var btn = findChild(panel, "btnMarket")
    verify(btn !== null)
    btn.clicked()
    wait(20)
    compare(panel.marketOpen, true)
    compare(card.visible, true)
    init()
    toggle.toggled()
    compare(rec.cmd, "hey-er0s mcp toggle fetch")
    compare(rec.close, false)
    panel.marketOpen = false
    panel.mcpTools = []
  }
}
