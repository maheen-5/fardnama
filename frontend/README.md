# FardNama app (Flutter)

The one FardNama frontend. Victims sign in and work through nine steps on
their own case; operators sign in to the **System Console**. The account's
role (from the backend) decides which one opens. Everything shown comes from
the backend API: there is no demo data in the app.

**Chrome is the supported target** (the demo runs as a web app). The Windows
desktop build still compiles, but it is not tested for the demo.

## Run it

You need the Flutter SDK (3.x, stable channel) on your `PATH`
(`flutter doctor`) and a running backend (see
[`../backend/README_CORE.md`](../backend/README_CORE.md)).

**Launcher script** (from this folder, in PowerShell):

```powershell
.\run.ps1                                   # Chrome on http://localhost:5000
.\run.ps1 test                              # flutter analyze + flutter test
.\run.ps1 -ApiBaseUrl http://10.0.0.5:8000  # another backend
```

If PowerShell blocks the script, run it once with
`powershell -ExecutionPolicy Bypass -File .\run.ps1`.

**VS Code:** with the *Flutter* extension, pick **FardNama app (Chrome, port
5000)** in Run and Debug and press F5.

**Manually:**

```powershell
flutter pub get
flutter run -d chrome --web-hostname localhost --web-port 5000 `
  --dart-define=API_BASE_URL=http://localhost:8000
```

The web port is pinned to **5000** because the backend only accepts
cross-origin requests from the origins in `CORS_ORIGINS` (default
`http://localhost:5000,http://127.0.0.1:5000`). A different port fails with a
"cannot reach the server" banner.

`API_BASE_URL` is a compile-time setting (`--dart-define`); the default is
`http://localhost:8000`.

## Accounts

- **Victims** create their own account on the sign-in page (email and a
  password of at least 10 characters).
- **Operators (admin)** are created on the server only:
  `python -m app.cli create-admin --email ops@example.org`.

The access token is kept in memory only. The refresh token is an HttpOnly
cookie the app never sees, so reloading the page restores the session
silently. One expired request triggers one silent refresh; if that fails, the
app returns to the sign-in page.

## What each part does

Victim app (`lib/screens/victim/`):

1. **Add evidence**: pick files (PNG, JPG, WEBP, BMP, TIFF, PDF, DOCX, TXT, up
   to 10 MB) and/or paste text, give consent, upload.
2. **Read & organize**: the ten pipeline stages of every upload, coloured
   from the real upload response.
3. **Understand**: per-item label, confidence, review and doxxing flags; the
   optional SLM summary (requested, then polled every 5 s; it never blocks).
4. **Assessment**: the rule-based severity, plus static PECA 2016 reference
   text, clearly marked as not AI output.
5. **Timeline**: the custody log events from the API.
6. **Vault**: each item's SHA-256 with a copy button, the ELA panel for
   images, and "Verify a file", which hashes a file in the browser and
   compares it with the stored items.
7. **Report**: consent and the include-text option, then download the PDF.
8. **Support**: NCCIA and helpline guidance (not legal advice).
9. **Safety**: SOS simulation, my cases, delete case (crypto-shredding, with
   confirmation), language, sign out.

System Console (`lib/screens/admin/`): health board, cases table (owners as
pseudonyms), pipeline inspector (hash chain, CIDs, Merkle root history,
**Verify ledger** and **Verify on-chain**) and a live view that polls every
5 s. It shows integrity metadata only; the admin API never returns decrypted
evidence, text, labels, summaries or reports.

## Source structure

- `lib/main.dart`: the app, and the gate (restore session, privacy notice,
  sign-in, then victim app or console by role).
- `lib/app_scope.dart`: makes the API client, session and language available.
- `lib/api/`: `api_client.dart` (typed client, errors, silent refresh),
  `models.dart` (lenient JSON parsing), `platform/` (browser HTTP client with
  credentials, file download).
- `lib/auth/session.dart`: who is signed in (`ChangeNotifier`).
- `lib/screens/auth/`: privacy notice and sign-in / sign-up.
- `lib/screens/victim/`: `case_controller.dart` (state of the open case) and
  the nine steps.
- `lib/screens/admin/admin_console.dart`: the System Console.
- `lib/widgets/`: shared building blocks (`common.dart` banners, skeletons,
  hashes, badges; `pipeline_stages.dart`; `layout.dart`;
  `case_companion_widgets.dart` cards, timeline rows, SOS dialog).
- `lib/l10n/app_copy.dart`: English and Urdu text (Urdu is right-to-left).
- `lib/theme/app_theme.dart`: palette and Material theme.
- `test/app_test.dart`: widget tests against a fake backend (sign-in routing,
  upload and pipeline, error banners, every screen at 1280×720 in both
  languages).

The original HTML design prototype is archived in
[`../docs/archive/ui-prototype/`](../docs/archive/ui-prototype/).
