import QtQuick
import QtQuick.Window
import qs.Commons
// Qualificado: desde o Qt 6.12 um `Color` solto resolve para o tipo Color do próprio QtQuick.
import qs.Commons as Commons

// Janela standalone do painel do Er0s via Qt puro (PySide6) — o caminho pra
// fora do Omarchy (Ubuntu etc., onde não há quickshell). Carregada por
// bin/jarvis-panel.py, que expõe `bridge` (estado + execução de comandos).
Window {
  id: win
  visible: true
  title: "Er0s"
  color: Commons.Color.popups.background
  width: panel.implicitWidth + 36
  height: panel.implicitHeight + 32

  PanelContent {
    id: panel
    x: 18
    y: 16
    serviceState: bridge.serviceState
    detailText: bridge.detailText
    dictating: bridge.dictating
    installed: bridge.installed
    lang: bridge.lang
    config: bridge.config
    history: bridge.history
    mcpTools: bridge.mcpTools
    models: bridge.models
    onRunRequested: function(cmd, close) {
      bridge.run(cmd)
    }
    onModelsRefreshRequested: bridge.refreshModels()
    onCloseRequested: win.close()
  }
}
