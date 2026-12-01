# FardNama Flutter demonstration

This Flutter client recreates the screens and interaction flow in
[`../docs/ui-prototype/index_1.html`](../docs/ui-prototype/index_1.html).
It starts with a consent notice and mocked login, then presents all nine
prototype steps. The screens use example data and do not connect to a backend.
Selecting files only displays their names locally; it does not upload or store
them.

The processing screen includes the supplied Error Level Analysis (ELA) report
as fixed demonstration data. ELA highlights are explicitly described as
indications to review, not proof of image editing. SOS also only simulates an
alert and example nearby places; it does not access location or message anyone.

## Run the app

You need the Flutter SDK (3.x, stable channel) on your `PATH`. Check with
`flutter doctor`. Chrome is the simplest target because it needs no extra setup.

**Quickest: the launcher script.** From the repository root in PowerShell:

```powershell
cd frontend
.un.ps1            # Chrome (default)
.un.ps1 windows    # Windows desktop app
.un.ps1 test       # flutter analyze + flutter test
```

The script runs `flutter pub get` first, so it also works on a fresh clone.
If PowerShell blocks the script, run it once with
`powershell -ExecutionPolicy Bypass -File .un.ps1`.

**From VS Code:** install the *Flutter* extension, open the repository root,
choose **FardNama app (Chrome)** or **FardNama app (Windows desktop)** in the
Run and Debug panel, and press F5.

**Manually:**

```powershell
cd frontend
flutter pub get
flutter run -d chrome     # or: flutter run -d windows
```

While the app is running, press `r` in the terminal to hot-reload and `q` to quit.

### Windows desktop notes

Windows desktop builds require Visual Studio 2022 with the **Desktop
development with C++** workload and a Windows 10/11 SDK. If Flutter reports
that it cannot create plugin symlinks, enable Windows Developer Mode
(`start ms-settings:developers`), restart the terminal, and rerun
`flutter pub get`.

## Source structure

- `lib/main.dart` — Flutter entry point. Creates the `MaterialApp`, applies the
  shared theme, and opens the demonstration flow.
- `lib/screens/case_companion_screen.dart` — Screen state and layout: consent
  and login gates, language switching, responsive navigation, the nine step
  pages, file selection, and report-preview and chat interactions.
- `lib/widgets/case_companion_widgets.dart` — The presentational building
  blocks used by that screen (cards, rows, chat bubbles, timeline, vault
  entries, ELA rows) and the simulated SOS dialog.
- `lib/l10n/app_copy.dart` — English and Urdu interface copy and display text.
- `lib/models/demo_case.dart` — Step count and fixture values, including the
  ELA measurements copied from `backend/forensics_results/ela_report.json`.
- `lib/theme/app_theme.dart` — Shared palette and Material theme matching the
  prototype's beige, sage, olive, and dark-green design.
- `lib/screens/evidence_upload_screen.dart` — The earlier standalone backend
  upload screen. It remains available for later API integration but is not the
  current app entry screen.
- `lib/widgets/upload_widget.dart` — Reusable file picker and consent widget
  used by the standalone upload screen.
- `lib/services/api_service.dart` — Multipart upload client and response
  parsing for the backend evidence endpoint; not used by the demo flow.
- `test/case_companion_screen_test.dart` — Widget tests for consent/login
  progression and ELA report rendering.
- `test/upload_screen_test.dart` — Existing tests for the standalone API upload
  screen and result rendering.
- `run.ps1` — Launcher script (`pub get` + `flutter run`, or the checks).
- `pubspec.yaml` — Flutter package metadata, dependencies, and assets setup.
- `analysis_options.yaml` — Dart/Flutter lint configuration.
