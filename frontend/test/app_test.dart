import 'dart:convert';

import 'package:fardnama_app/api/api_client.dart';
import 'package:fardnama_app/api/models.dart';
import 'package:fardnama_app/l10n/app_copy.dart';
import 'package:fardnama_app/main.dart';
import 'package:fardnama_app/widgets/pipeline_stages.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

const _caseId = '6f1c2a9e-0000-4000-8000-000000000001';
const _evidenceId = '6f1c2a9e-0000-4000-8000-0000000000e1';
final _sha = 'a' * 64;

Map<String, dynamic> _session(String role) => {
      'access_token': 'token-$role',
      'token_type': 'bearer',
      'user': {'id': 'u-$role', 'email': '$role@example.org', 'role': role},
    };

Map<String, dynamic> _upload() => {
      'case_id': _caseId,
      'evidence_id': _evidenceId,
      'filename': 'pasted-text.txt',
      'size_bytes': 42,
      'sha256': _sha,
      'sha256_copy': _sha,
      'ocr_status': 'completed',
      'classification': {
        'status': 'ok',
        'label': 'Threat',
        'confidence': 0.91,
        'low_confidence': false,
        'doxxing_detected': false,
      },
      'forensics': {'status': 'not_applicable'},
      'severity': {'level': 'High', 'status': 'assessed', 'provisional': false},
      'ledger': {'events': 5, 'root': 'b' * 64, 'verified': true},
      'anchor': {'status': 'disabled'},
    };

/// A tiny fake of the FardNama API. [overrides] maps "METHOD /path" to a
/// status code, to simulate failures.
class FakeBackend {
  FakeBackend({this.role = 'victim', Map<String, int>? overrides})
      : overrides = overrides ?? {};

  final String role;
  final Map<String, int> overrides;
  final List<String> calls = [];
  bool hasCase = false;

  http.Client get client => MockClient(_handle);

  Future<http.Response> _handle(http.Request request) async {
    final key = '${request.method} ${request.url.path}';
    calls.add(key);
    final forced = overrides[key];
    if (forced != null) {
      return _json({'detail': 'forced $forced'}, forced);
    }
    switch (key) {
      case 'GET /health':
        return _json({
          'status': 'ok',
          'ocr': 'available',
          'classifier_loaded': true,
          'database': 'ok',
          'storage': 'local',
          'anchoring': 'disabled',
        });
      case 'POST /api/auth/login':
        final body = jsonDecode(request.body) as Map<String, dynamic>;
        if (body['password'] != 'a-long-test-passphrase') {
          return _json({'detail': 'Email or password is incorrect.'}, 401);
        }
        return _json(_session(role), 200,
            {'set-cookie': 'fardnama_refresh=r1; HttpOnly; Path=/api/auth'});
      case 'POST /api/auth/refresh':
        return _json({'detail': 'no session'}, 401);
      case 'GET /api/cases':
        return _json({
          'cases': [
            if (hasCase)
              {'case_id': _caseId, 'item_count': 1, 'severity_level': 'High',
                'anchor': {'status': 'disabled'}},
          ],
        });
      case 'POST /api/evidence/text':
        hasCase = true;
        return _json(_upload());
      case 'GET /api/cases/$_caseId':
        return _json({
          'case_id': _caseId,
          'items': [
            {
              'item_number': 1,
              'evidence_id': _evidenceId,
              'type': 'text',
              'extension': 'txt',
              'size_bytes': 42,
              'sha256': _sha,
              'sha256_copy': _sha,
              'ocr_status': 'completed',
              'classification': _upload()['classification'],
              'forensics': {'status': 'not_applicable'},
            },
          ],
          'severity': {'level': 'High', 'status': 'assessed', 'rationale': ['A threat.']},
          'ledger': {'events': 5, 'latest_root': 'b' * 64, 'verified': true},
          'anchor': {'status': 'disabled'},
        });
      case 'GET /api/cases/$_caseId/summary':
        return _json({'detail': 'none'}, 404);
      case 'GET /api/admin/health':
        return _json({
          for (final name in AdminHealth.order) name: {'ok': name != 'slm', 'detail': 'x'},
        });
      case 'GET /api/cases/$_caseId/timeline':
        return _json({
          'entries': [
            {'position': 1, 'timestamp': '2026-12-01T10:00:00Z', 'case_level': false,
              'item_number': 1, 'stage': 'INGEST', 'description': 'received',
              'output_hash': _sha},
          ],
        });
      case 'GET /api/admin/cases':
        return _json({
          'note': 'metadata only',
          'cases': [
            {'case_id': _caseId, 'owner': '1a2b3c4d', 'item_count': 1, 'event_count': 5,
              'last_event_ms': 1764583200000, 'severity_level': 'High',
              'latest_root': 'b' * 64, 'anchor': {'status': 'disabled'}},
          ],
        });
      case 'GET /api/admin/cases/$_caseId/pipeline':
        return _json({
          'case_id': _caseId,
          'owner': '1a2b3c4d',
          'items': [
            {'item_number': 1, 'size_bytes': 42, 'cid_original': 'bafy' * 10},
          ],
          'events': [
            for (var i = 1; i <= 5; i++)
              {'case_seq': i, 'stage': 'INGEST', 'subject': 'Item 1',
                'timestamp_ms': 1764583200000 + i, 'output_hash': _sha,
                'prev_entry_hash': 'c' * 64, 'entry_hash': 'd' * 64},
          ],
          'roots': [
            {'index': 1, 'root': 'b' * 64, 'event_count': 5},
          ],
          'anchor': {'status': 'disabled'},
        });
      case 'POST /api/admin/cases/$_caseId/verify':
        return _json({'ok': true, 'problems': [], 'events_checked': 5, 'roots_checked': 1});
      case 'POST /api/admin/cases/$_caseId/verify-chain':
        return _json({'status': 'disabled', 'ok': null, 'problems': [], 'pending': [],
          'checked': 0, 'detail': 'Anchoring is disabled on this server.'});
    }
    return _json({'detail': 'not found'}, 404);
  }

  http.Response _json(Object body, [int status = 200, Map<String, String>? extra]) =>
      http.Response(
        jsonEncode(body),
        status,
        headers: {'content-type': 'application/json', ...?extra},
      );
}

Future<void> _pumpApp(WidgetTester tester, FakeBackend backend) async {
  tester.view.physicalSize = const Size(1280, 720);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final api = ApiClient(
      baseUrl: 'http://test', httpClient: backend.client, cookiesByBrowser: false);
  await tester.pumpWidget(FardNamaApp(api: api, adminPollInterval: const Duration(hours: 1)));
  await tester.pumpAndSettle();
}

Future<void> _tap(WidgetTester tester, String key) async {
  final finder = find.byKey(ValueKey(key));
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

Future<void> _signIn(WidgetTester tester, {String password = 'a-long-test-passphrase'}) async {
  await _tap(tester, 'accept-notice');
  await _tap(tester, 'notice-continue');
  await tester.enterText(find.byKey(const ValueKey('email')), 'someone@example.org');
  await tester.enterText(find.byKey(const ValueKey('password')), password);
  await _tap(tester, 'auth-submit');
}

void main() {
  final t = AppCopy(false);

  testWidgets('a victim signs in and lands in the case companion', (tester) async {
    final backend = FakeBackend();
    await _pumpApp(tester, backend);
    await _signIn(tester);

    expect(find.text(t('uploadTitle')), findsOneWidget);
    expect(find.byKey(const ValueKey('admin-console')), findsNothing);
    expect(backend.calls, contains('GET /api/cases'));
  });

  testWidgets('pasted text is uploaded and its pipeline renders', (tester) async {
    final backend = FakeBackend();
    await _pumpApp(tester, backend);
    await _signIn(tester);

    await tester.enterText(find.byKey(const ValueKey('paste-text')), 'tum ko dekh lunga');
    await _tap(tester, 'upload-consent');
    await _tap(tester, 'upload-button');

    expect(backend.calls, contains('POST /api/evidence/text'));
    await _tap(tester, 'see-processing');

    for (final id in ['received', 'hashed', 'encrypted', 'stored', 'text', 'classify',
        'forensics', 'severity', 'ledger', 'anchor']) {
      expect(find.byKey(ValueKey('stage-$id')), findsOneWidget, reason: id);
    }
    expect(find.textContaining(t('label_Threat')), findsWidgets);
  });

  testWidgets('an admin signs in and sees the System Console only', (tester) async {
    final backend = FakeBackend(role: 'admin');
    await _pumpApp(tester, backend);
    await _signIn(tester);

    expect(find.byKey(const ValueKey('admin-console')), findsOneWidget);
    expect(find.byKey(const ValueKey('operator-note')), findsOneWidget);
    expect(find.byKey(const ValueKey('health-database')), findsOneWidget);
    expect(find.text(t('uploadTitle')), findsNothing);
    expect(backend.calls.where((c) => c.startsWith('GET /api/cases')), isEmpty);
  });

  testWidgets('a wrong password shows a friendly banner, never an exception', (tester) async {
    await _pumpApp(tester, FakeBackend());
    await _signIn(tester, password: 'not-the-right-one');

    expect(find.byKey(const ValueKey('error-banner')), findsOneWidget);
    expect(find.text(t('authFailed')), findsOneWidget);
    expect(find.textContaining('Exception'), findsNothing);
    expect(find.textContaining('ApiError'), findsNothing);
  });

  testWidgets('a 503 shows a friendly error banner', (tester) async {
    final backend = FakeBackend(role: 'admin', overrides: {'GET /api/admin/health': 503});
    await _pumpApp(tester, backend);
    await _signIn(tester);

    expect(find.byKey(const ValueKey('error-banner')), findsOneWidget);
    expect(find.textContaining('Exception'), findsNothing);
  });

  testWidgets('a 401 that cannot be refreshed returns to sign-in', (tester) async {
    final backend = FakeBackend(role: 'admin', overrides: {'GET /api/admin/health': 401});
    await _pumpApp(tester, backend);
    await _signIn(tester);

    expect(backend.calls, contains('POST /api/auth/refresh'));
    expect(find.byKey(const ValueKey('admin-console')), findsNothing);
    expect(find.byKey(const ValueKey('auth-submit')), findsOneWidget);
    expect(find.text(t('errSession')), findsOneWidget);
  });

  testWidgets('pipeline stages render from an upload response', (tester) async {
    final result = UploadResult.fromJson(_upload());
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
        body: PipelineStages(stages: stagesFromUpload(t, result, usesIpfs: true), runId: 'r1'),
      ),
    ));
    await tester.pumpAndSettle();
    expect(find.byWidgetPredicate(
        (w) => w.key is ValueKey && '${(w.key as ValueKey).value}'.startsWith('stage-')),
        findsNWidgets(10));
    expect(find.text(t('stageStoredIpfs')), findsOneWidget);
  });

  for (final urdu in [false, true]) {
    testWidgets('every victim step renders at 1280x720 (urdu: $urdu)', (tester) async {
      final backend = FakeBackend()..hasCase = true;
      await _pumpApp(tester, backend);
      if (urdu) await tester.tap(find.text('اردو').first);
      await tester.pumpAndSettle();
      await _signIn(tester);
      for (var step = 1; step < 9; step++) {
        await _tap(tester, 'next-step');
      }
      expect(backend.calls, contains('GET /api/cases/$_caseId/timeline'));
      expect(find.byKey(const ValueKey('delete-case')), findsOneWidget);
    });

    testWidgets('every admin tab renders at 1280x720 (urdu: $urdu)', (tester) async {
      final backend = FakeBackend(role: 'admin');
      await _pumpApp(tester, backend);
      if (urdu) await tester.tap(find.text('اردو').first);
      await tester.pumpAndSettle();
      await _signIn(tester);
      await _tap(tester, 'admin-tab-1');
      await _tap(tester, 'inspect-$_caseId');
      await _tap(tester, 'verify-ledger');
      await _tap(tester, 'verify-chain');
      expect(find.byKey(const ValueKey('hash-chain')), findsOneWidget);
      expect(find.text(AppCopy(urdu)('ledgerPass')), findsOneWidget);
      await _tap(tester, 'admin-tab-3');
      expect(find.byKey(const ValueKey('live-newest')), findsOneWidget);
      // Leave the live view so its poll timer is cancelled.
      await _tap(tester, 'admin-tab-0');
    });
  }
}
