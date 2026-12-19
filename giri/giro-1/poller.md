---
modello: auto
tipo: file
file:
  - app/qs/StatusPoller.qml
---
GOAL: poll status every 2 seconds only when needed, otherwise every 10 seconds, and probe config every 2 minutes.

1. Replace the line `property bool dictating: false` with these two lines (keep the following `property bool installed: true` line):
```qml
  property bool dictating: false
  property bool popupOpen: false
```
2. Replace the line `property string lang: "en"` with this line followed by the fastPoll property, so the top block reads:
```qml
  property string serviceState: "off"   // "on" | "off" | "paused"
  property string detailText: ""
  property bool dictating: false
  property bool installed: true
  property bool popupOpen: false
  property string lang: "en"
  property var config: ({})

  readonly property bool fastPoll: popupOpen || dictating || serviceState === "on" || serviceState === "manual"
```
3. Replace the whole Timer block that starts with `  Timer {` and has `interval: 2000` with this code:
```qml
  Timer {
    id: pollTimer
    interval: poller.fastPoll ? 2000 : 10000
    running: true
    repeat: true
    triggeredOnStart: true
    onTriggered: poller.refreshStatus()
  }

  onFastPollChanged: pollTimer.restart()
```
4. Replace `interval: 30000` with `interval: 120000`.
5. Do nothing else.

CHECK:
- `StatusPoller.qml` has `fastPoll` and `interval: poller.fastPoll ? 2000 : 10000`
- the only file touched is `app/qs/StatusPoller.qml`
