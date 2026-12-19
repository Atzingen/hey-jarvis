---
modello: auto
tipo: file
file:
  - app/qs/PanelContent.qml
---
GOAL: make every dynamic panel Text render plain text and every animation use Style.duration.

1. In the `Text` block with `id: titleText`, add the line `textFormat: Text.PlainText` immediately after `id: titleText`.
2. In the `Text` block with `id: metaText`, add the line `textFormat: Text.PlainText` immediately after `id: metaText`.
3. Replace every occurrence of `Behavior on opacity { NumberAnimation { duration: 160 } }` (two occurrences) with `Behavior on opacity { NumberAnimation { duration: Style.duration(160) } }`.
4. Replace every occurrence of `Behavior on color { ColorAnimation { duration: 160 } }` (two occurrences) with `Behavior on color { ColorAnimation { duration: Style.duration(160) } }`.
5. Replace `Behavior on border.color { ColorAnimation { duration: 160 } }` with `Behavior on border.color { ColorAnimation { duration: Style.duration(160) } }`.
6. Replace `Behavior on x { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }` with `Behavior on x { NumberAnimation { duration: Style.duration(140); easing.type: Easing.OutCubic } }`.
7. Replace the two lines:
```
              NumberAnimation { to: 0.25; duration: 450 }
              NumberAnimation { to: 1.0; duration: 450 }
```
with:
```
              NumberAnimation { to: 0.25; duration: Style.duration(450) }
              NumberAnimation { to: 1.0; duration: Style.duration(450) }
```
8. In the `Text` block with `id: capText`, add the line `textFormat: Text.PlainText` immediately after `id: capText`.
9. In the KeyRow action `Text` block that starts with `Text {` then `anchors.verticalCenter: parent.verticalCenter` then `width: keyRow.width - keyRow.keyWidth - keyRow.spacing`, add `textFormat: Text.PlainText` as the first line inside the `Text {` block.
10. In the VoiceRow phrase `Text` block (the one whose first line after `Text {` is `text: voiceRow.phrase`), add `textFormat: Text.PlainText` as the first line inside the block.
11. In the VoiceRow action `Text` block (the one whose first line after `Text {` is `text: voiceRow.action`), add `textFormat: Text.PlainText` as the first line inside the block.
12. In the Chip label `Text` block (the one whose first line after `Text {` is `text: chip.label`), add `textFormat: Text.PlainText` as the first line inside the block.
13. In the Chip value `Text` block (the one whose first line after `Text {` is `text: chip.value`), add `textFormat: Text.PlainText` as the first line inside the block.
14. In the hero status `Text` block whose first line after `Text {` is `width: parent.width - stateDot.width - parent.spacing`, add `textFormat: Text.PlainText` as the first line inside the block.
15. In the voice intro `Text` block whose first line after `Text {` is `width: parent.width` and second line is `text: panel.str.intro`, add `textFormat: Text.PlainText` as the first line inside the block.
16. In the dictation intro `Text` block whose first line after `Text {` is `width: parent.width` and second line is `text: panel.str.dictIntro`, add `textFormat: Text.PlainText` as the first line inside the block.
17. In the footer hint `Text` block whose first line after `Text {` is `anchors.horizontalCenter: parent.horizontalCenter` and second line is `text: panel.str.footHint`, add `textFormat: Text.PlainText` as the first line inside the block.
18. Do nothing else.

CHECK:
- `PanelContent.qml` has no remaining `duration: 160`, `duration: 140` or `duration: 450` bare values
- the dynamic Text blocks listed in steps 1, 2 and 8 to 17 set `textFormat: Text.PlainText`
- the only file touched is `app/qs/PanelContent.qml`
