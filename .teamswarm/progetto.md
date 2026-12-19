# hey-er0s (Italian voice assistant for Omarchy: Python + QML)

- Repo layout: Python code in `bin/`, QML in `BarWidget.qml` and `app/qs/`, tests in `tests/` (unittest, standard library only).
- Never add dependencies, never touch files outside the order, never write secrets.
- You have no terminal: the gate runs `python3 -m unittest` on touched test files. Never claim tests pass.
- Shared QML (`app/qs/*.qml`) runs both inside the Omarchy shell and in the standalone PySide6 app. The standalone `app/qs/Commons` exposes only `Color`, `Style`, `Util`: do not use `Commons.Translations` or other Omarchy-only modules in `app/qs/*.qml`.
- `BarWidget.qml` runs only inside omarchy-shell and may use `Commons.Translations` with the flat JSON catalogs in `i18n/` (`en.json`, `it.json`, `pt-BR.json`).
- Every QML `Text` that shows dynamic or untrusted data must set `textFormat: Text.PlainText`.
- Every QML animation duration must use `Style.duration(ms)`.
- Keep the user-facing languages Italian, Portuguese and English working.
- Do not touch `manifest.json` unless the order says so.
