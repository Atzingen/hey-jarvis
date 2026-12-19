---
modello: auto
tipo: file
file:
  - BarWidget.qml
---
GOAL: move the bar widget texts to Commons.Translations, sanitize tooltip markup and pass popup state to the poller.

1. Replace the entire content of `BarWidget.qml` with exactly this code:
```qml
import QtQuick
import Quickshell
import qs.Commons
// Qualificado: desde o Qt 6.12 um `Color` solto resolve para o tipo Color do próprio QtQuick.
import qs.Commons as Commons
import qs.Ui
import "app/qs" as Shared

// Er0s bar widget. The icon shows the voice-launcher.service state; hovering
// shows a one-line tooltip ("Er0s — active"), a click opens the panel
// (PanelContent.qml — the same QML the standalone `jarvis app` window renders).
// State plumbing lives in StatusPoller.qml, also shared.
// Texts follow the `language` key of ~/.config/jarvis/config.toml through the
// i18n catalogs of the Omarchy shell.
BarWidget {
  id: root
  moduleName: "autcir.hey-er0s"

  property bool popupOpen: false

  readonly property bool isOn: poller.serviceState === "on" || poller.serviceState === "manual"
  readonly property bool isPaused: poller.serviceState === "paused"
  readonly property string pluginDir: String(Qt.resolvedUrl(".")).replace(/^file:\/\//, "").replace(/\/$/, "")
  readonly property string fontFamily: bar ? bar.fontFamily : Style.font.family

  // Short state for the tooltip; the panel carries the full status line.
  readonly property string stateWord: !poller.installed ? strings.t("state.notInstalled")
    : poller.dictating ? strings.t("state.dictating")
    : poller.serviceState === "manual" ? strings.t("state.manual")
    : isOn ? strings.t("state.active")
    : isPaused ? strings.t("state.paused")
    : strings.t("state.off")

  // Tooltips are rendered by Omarchy components whose Text format we do not
  // control: strip markup-shaped input before handing dynamic text over.
  function plainText(value) {
    return String(value).replace(/<[^>]*>/g, "")
  }

  // Popout contract the bar expects on the widget root (requestPopout closes
  // the previous panel through close(); shell.summon/toggle route via
  // open/close/opened).
  readonly property bool opened: popupOpen
  function open() { popupOpen = true }
  function close() { popupOpen = false }
  function togglePanel() { popupOpen = !popupOpen }

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  function run(cmd, close) {
    if (!root.bar) return
    root.bar.run(cmd)
    poller.refreshSoon()
    if (close) root.popupOpen = false
  }

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  Shared.StatusPoller { id: poller; popupOpen: root.popupOpen }

  onPopupOpenChanged: if (popupOpen) poller.probeNow()

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: poller.dictating ? "󰍬" : root.isOn ? "󰧑" : root.isPaused ? "󱍎" : "󱍄"
    active: poller.serviceState === "on" || poller.dictating  // modo manual: cérebro sem cor de ativo
    // Active state in the theme accent (the bar default falls back to `urgent`, red).
    activeColor: poller.dictating ? Commons.Color.urgent : Commons.Color.accent
    tooltipText: root.popupOpen ? "" : root.plainText(strings.t("bar.tooltip").arg(root.stateWord))

    onPressed: function(b) {
      if (!root.bar) return
      if (b === Qt.RightButton) {
        if (poller.installed) {
          root.run("hey-er0s pause 30m && notify-send -t 1500 Er0s '"
            + root.plainText(strings.t("bar.pausedToast")).replace(/'/g, "") + "'")
        }
      }
      else if (b === Qt.MiddleButton) { if (poller.installed) root.run("hey-er0s dictate toggle") }
      else root.togglePanel()
    }
  }

  // Click-mode popup: the bar coordinates it with the other panels and a
  // Hyprland focus grab closes it on any click outside the card or the bar.
  PopupCard {
    id: popup
    anchorItem: button
    bar: root.bar
    owner: root
    open: root.popupOpen
    contentWidth: popup.fittedContentWidth(panelContent.implicitWidth + popup.padding * 2
      + Border.left(popup.borderSpec) + Border.right(popup.borderSpec))
    contentHeight: popup.fittedContentHeight(panelContent.implicitHeight)

    Shared.PanelContent {
      id: panelContent
      serviceState: poller.serviceState
      detailText: poller.detailText
      dictating: poller.dictating
      installed: poller.installed
      lang: poller.lang
      config: poller.config
      pluginDir: root.pluginDir
      fontFamily: root.fontFamily
      onRunRequested: function(cmd, close) { root.run(cmd, close) }
    }
  }
}
```
2. Do nothing else.

CHECK:
- `BarWidget.qml` has `Commons.Translations` and `plainText`
- the only file touched is `BarWidget.qml`
