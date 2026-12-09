import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import '../../../api/platform/http_client.dart';

/// The inspector token can be baked in for demos:
/// `flutter run --dart-define=INSPECTOR_TOKEN=...`. Otherwise the page asks
/// for it and keeps it in memory only.
const String inspectorTokenDefine = String.fromEnvironment('INSPECTOR_TOKEN');

/// One stage of the pipeline as the backend describes it (GET /inspector/steps).
class StepInfo {
  const StepInfo(this.id, this.title, this.scope, this.about);

  final String id;
  final String title;
  final String scope; // "item" or "case"
  final String about;

  factory StepInfo.fromJson(Map<String, dynamic> j) => StepInfo(
      '${j['id']}', '${j['title'] ?? j['id']}', '${j['scope'] ?? 'item'}', '${j['about'] ?? ''}');

  Map<String, dynamic> toJson() => {'id': id, 'title': title, 'scope': scope, 'about': about};
}

/// Everything the page knows about one run, rebuilt from the run's events
/// exactly like the original inspector page did.
class RunState {
  RunState(Map<String, dynamic> meta)
      : meta = Map<String, dynamic>.from(meta),
        status = '${meta['status'] ?? 'created'}',
        stepStatus = {
          for (final e in ((meta['step_status'] as Map?) ?? const {}).entries)
            '${e.key}': '${e.value}'
        },
        current = meta['current'] as String?;

  Map<String, dynamic> meta;
  final List<Map<String, dynamic>> events = [];
  final Map<String, List<Map<String, dynamic>>> byStep = {};
  String status;
  Map<String, String> stepStatus;
  String? current;
  String? nextStep;
  String? error;

  String get id => '${meta['id']}';
  String get filename => '${meta['filename'] ?? '…'}';
  int? get number => meta['number'] is int ? meta['number'] as int : null;
  String? get caseId => meta['case_id'] as String?;
  int? stepMs(String step) {
    final ms = (meta['step_ms'] as Map?)?[step];
    return ms is num ? ms.round() : null;
  }

  List<Map<String, dynamic>> details(String step) =>
      (byStep[step] ?? const []).where((e) => e['kind'] == 'detail').toList();

  List<Map<String, dynamic>> logs(String step) =>
      (byStep[step] ?? const []).where((e) => e['kind'] == 'log').toList();

  void apply(Map<String, dynamic> e) {
    events.add(e);
    final kind = e['kind'];
    final step = e['step'] as String?;
    if ((kind == 'detail' || kind == 'log') && step != null) {
      (byStep[step] ??= []).add(e);
    }
    if (kind == 'step_status' && step != null) {
      stepStatus[step] = '${e['status']}';
      if (e['status'] == 'running') {
        current = step;
        nextStep = null;
        status = 'running';
      }
    }
    if (kind == 'paused') {
      status = 'paused';
      nextStep = e['next'] as String?;
      current = nextStep;
    }
    if (kind == 'step_done' && step != null) {
      meta['step_ms'] = {...((meta['step_ms'] as Map?) ?? const {}), step: e['ms']};
    }
    const ends = {'run_done': 'done', 'run_failed': 'failed', 'run_stopped': 'stopped'};
    if (ends.containsKey(kind)) {
      final m = e['meta'];
      if (m is Map) {
        final id = meta['id'];
        meta.addAll(Map<String, dynamic>.from(m));
        meta['id'] = id;
      }
      status = ends[kind]!;
      if (kind == 'run_failed') error = '${e['error']}';
    }
  }
}

class TermLine {
  const TermLine(this.t, this.tag, this.text, this.cls, {this.status});

  final int t;
  final String tag;
  final String text;
  final String cls; // run | log | test
  final String? status;
}

class TestState {
  List<Map<String, dynamic>> suites = [];
  final List<TermLine> lines = [];
  Map<String, dynamic>? counts;
  bool running = false;
  String? done;
}

enum Connection { none, connecting, live, lost, disabled, unauthorized, offline }

class InspectorException implements Exception {
  const InspectorException(this.status, this.message);

  final int status;
  final String message;

  @override
  String toString() => message;
}

/// Talks to the Pipeline Inspector API (`/api/inspector`, mounted only when the
/// server has INSPECTOR_TOKEN) and keeps the runs, the terminal and the tests.
///
/// The token travels as the `token` query parameter the API accepts, so no
/// extra header (and no CORS change) is needed. Updates are polled from
/// `/events?after=cursor`, the same cursor the original page used for SSE.
class InspectorStore extends ChangeNotifier {
  InspectorStore._();

  static final InspectorStore instance = InspectorStore._();

  http.Client? _client;
  http.Client get _http => _client ??= createHttpClient();

  String baseUrl = '';
  String? token = inspectorTokenDefine.isEmpty ? null : inspectorTokenDefine;
  Connection connection = Connection.none;
  String? connectionError;

  List<StepInfo> steps = [];
  final Map<String, RunState> runs = {};
  final List<String> runOrder = [];
  String? selectedRunId;
  Map<String, dynamic> status = {};
  final List<TermLine> terminal = [];
  final TestState tests = TestState();

  /// Bumped whenever a stage of the selected run changes, so the page can follow it.
  int _cursor = 0;
  Timer? _poll;
  Timer? _statusTimer;
  bool _polling = false;
  int _attached = 0;
  int _failures = 0;

  RunState? get run => selectedRunId == null ? null : runs[selectedRunId];
  bool get isLive => connection == Connection.live || connection == Connection.lost;
  bool get offline => connection == Connection.offline;
  bool get hasData => isLive || offline;

  String title(String? id) =>
      steps.firstWhere((s) => s.id == id, orElse: () => StepInfo(id ?? '', id ?? '', '', '')).title;

  // ---- lifecycle --------------------------------------------------------------------------

  void attach(String apiBase) {
    _attached++;
    if (baseUrl != apiBase) {
      baseUrl = apiBase;
    }
    if (token != null && connection == Connection.none) {
      connect(token!);
    } else if (isLive) {
      _startTimers();
    }
  }

  void detach() {
    _attached = (_attached - 1).clamp(0, 1 << 20);
    if (_attached == 0) _stopTimers();
  }

  void _startTimers() {
    _poll ??= Timer.periodic(const Duration(milliseconds: 800), (_) => _pollOnce());
    _statusTimer ??= Timer.periodic(const Duration(seconds: 20), (_) => refreshStatus());
  }

  void _stopTimers() {
    _poll?.cancel();
    _poll = null;
    _statusTimer?.cancel();
    _statusTimer = null;
  }

  void disconnect() {
    _stopTimers();
    token = null;
    connection = Connection.none;
    connectionError = null;
    runs.clear();
    runOrder.clear();
    selectedRunId = null;
    terminal.clear();
    status = {};
    notifyListeners();
  }

  /// Leaves a replayed recording and reconnects with the token, if there is one.
  Future<void> goLive() async {
    runs.clear();
    runOrder.clear();
    selectedRunId = null;
    terminal.clear();
    connection = Connection.none;
    if (token != null) {
      await connect(token!);
    } else {
      notifyListeners();
    }
  }

  // ---- transport --------------------------------------------------------------------------

  Uri _uri(String path, [Map<String, String>? query]) {
    final uri = Uri.parse('$baseUrl/api/inspector$path');
    return uri.replace(queryParameters: {...uri.queryParameters, ...?query, 'token': token ?? ''});
  }

  Future<dynamic> _get(String path, [Map<String, String>? query]) async {
    final response = await _http.get(_uri(path, query)).timeout(const Duration(seconds: 30));
    return _decode(response);
  }

  Future<dynamic> _post(String path, [Map<String, String>? query]) async {
    final response = await _http.post(_uri(path, query)).timeout(const Duration(seconds: 30));
    return _decode(response);
  }

  dynamic _decode(http.Response response) {
    final body = response.bodyBytes.isEmpty ? null : jsonDecode(utf8.decode(response.bodyBytes));
    if (response.statusCode >= 200 && response.statusCode < 300) return body;
    final detail = body is Map && body['detail'] is String
        ? body['detail'] as String
        : 'HTTP ${response.statusCode}';
    throw InspectorException(response.statusCode, detail);
  }

  // ---- boot -------------------------------------------------------------------------------

  Future<void> connect(String value) async {
    token = value.trim();
    connection = Connection.connecting;
    connectionError = null;
    notifyListeners();
    try {
      final rawSteps = await _get('/steps') as List;
      steps = [for (final s in rawSteps) StepInfo.fromJson(Map<String, dynamic>.from(s as Map))];
      final latest = await _get('/events', {'after': '999999999'}) as Map;
      _cursor = (latest['latest'] as num?)?.toInt() ?? 0;
      runs.clear();
      runOrder.clear();
      terminal.clear();
      final metas = (await _get('/runs') as List).reversed.toList();
      final logLines = <Map<String, dynamic>>[];
      for (final m in metas) {
        final full = await _get('/runs/${(m as Map)['id']}') as Map;
        final r = _ingest(Map<String, dynamic>.from(full['meta'] as Map),
            [for (final e in full['events'] as List) Map<String, dynamic>.from(e as Map)]);
        logLines.addAll(r.events.where((e) => e['kind'] == 'log'));
      }
      logLines.sort((a, b) => (a['seq'] as num).compareTo(b['seq'] as num));
      for (final e in logLines.skip((logLines.length - 600).clamp(0, 1 << 30))) {
        _term(TermLine(_int(e['t']), '${e['tag']}', '${e['text']}', 'run'));
      }
      selectedRunId = runOrder.isEmpty ? null : runOrder.first;
      connection = Connection.live;
      _failures = 0;
      if (_attached > 0) _startTimers();
      notifyListeners();
      await refreshStatus();
    } on InspectorException catch (e) {
      connection = e.status == 401
          ? Connection.unauthorized
          : e.status == 404
              ? Connection.disabled
              : Connection.lost;
      connectionError = e.message;
      if (e.status == 401) token = null;
      notifyListeners();
    } catch (e) {
      connection = Connection.lost;
      connectionError = 'Cannot reach the backend ($e)';
      notifyListeners();
    }
  }

  RunState _ingest(Map<String, dynamic> meta, List<Map<String, dynamic>> events) {
    final id = '${meta['id']}';
    final r = runs[id] ?? RunState(meta);
    runs[id] = r;
    if (!runOrder.contains(id)) runOrder.insert(0, id);
    for (final e in events) {
      r.apply(e);
    }
    r.meta = Map<String, dynamic>.from(meta);
    r.status = '${meta['status']}';
    r.stepStatus = {
      for (final e in ((meta['step_status'] as Map?) ?? const {}).entries) '${e.key}': '${e.value}'
    };
    r.current = meta['current'] as String?;
    if (r.status == 'paused') r.nextStep = r.current;
    return r;
  }

  Future<void> refreshStatus() async {
    if (!isLive) return;
    try {
      status = Map<String, dynamic>.from(await _get('/status') as Map);
      notifyListeners();
    } catch (_) {}
  }

  // ---- live events ------------------------------------------------------------------------

  /// Fired for each new event of the selected run (the page uses it to follow along).
  void Function(Map<String, dynamic> event)? onRunEvent;

  Future<void> _pollOnce() async {
    if (_polling || !isLive) return;
    _polling = true;
    try {
      final body = await _get('/events', {'after': '$_cursor'}) as Map;
      final events = [for (final e in body['events'] as List) Map<String, dynamic>.from(e as Map)];
      if (connection == Connection.lost) connection = Connection.live;
      _failures = 0;
      for (final e in events) {
        _cursor = (e['seq'] as num).toInt() > _cursor ? (e['seq'] as num).toInt() : _cursor;
        _onEvent(e);
      }
      if (events.isNotEmpty) notifyListeners();
    } catch (_) {
      _failures++;
      if (_failures >= 3 && connection != Connection.lost) {
        connection = Connection.lost;
        notifyListeners();
      }
    } finally {
      _polling = false;
    }
  }

  void _onEvent(Map<String, dynamic> e) {
    final channel = e['channel'];
    if (channel == 'run') {
      final id = '${e['run']}';
      var r = runs[id];
      if (r == null) {
        r = RunState(e['meta'] is Map
            ? Map<String, dynamic>.from(e['meta'] as Map)
            : {'id': id, 'filename': '…', 'step_status': {}});
        runs[id] = r;
        runOrder.insert(0, id);
      }
      r.apply(e);
      if (e['kind'] == 'run_started' && e['meta'] is Map) {
        r.meta = Map<String, dynamic>.from(e['meta'] as Map);
        // A new run takes the screen, like the original page.
        selectedRunId = id;
      }
      if (e['kind'] == 'log') {
        _term(TermLine(_int(e['t']), '${e['tag']}', '${e['text']}', 'run'));
      }
      if (id == selectedRunId) onRunEvent?.call(e);
    } else if (channel == 'log') {
      final level = '${e['level']}';
      final logger = '${e['logger'] ?? 'log'}'.split('.').last;
      _term(TermLine(_int(e['t']), level == 'INFO' ? logger : level, '${e['text']}', 'log'));
    } else if (channel == 'test') {
      _onTest(e);
    }
  }

  void _onTest(Map<String, dynamic> e) {
    final t = tests;
    final kind = e['kind'];
    if (kind == 'started') {
      t.lines
        ..clear()
        ..add(TermLine(_int(e['t']), 'test', '\$ ${e['command']}', 'test'));
      t.counts = {'passed': 0, 'failed': 0, 'skipped': 0};
      t.done = null;
      t.running = true;
    } else if (kind == 'line') {
      t.lines.add(TermLine(_int(e['t']), '${e['status'] ?? 'test'}', '${e['text']}', 'test',
          status: e['status'] as String?));
      if (e['counts'] is Map) t.counts = Map<String, dynamic>.from(e['counts'] as Map);
    } else if (kind == 'finished') {
      if (e['counts'] is Map) t.counts = Map<String, dynamic>.from(e['counts'] as Map);
      t.running = false;
      t.done = 'finished in ${e['seconds']}s, exit code ${e['exit_code']}';
    }
    final text = e['text'] ??
        (kind == 'started'
            ? '\$ ${e['command']}'
            : kind == 'finished'
                ? t.done
                : '');
    _term(TermLine(_int(e['t']), '${e['status'] ?? 'test'}', '$text', 'test',
        status: e['status'] as String?));
  }

  void _term(TermLine line) {
    terminal.add(line);
    if (terminal.length > 1500) terminal.removeRange(0, terminal.length - 1500);
  }

  void clearTerminal() {
    terminal.clear();
    notifyListeners();
  }

  void selectRun(String id) {
    selectedRunId = id;
    notifyListeners();
  }

  // ---- actions ----------------------------------------------------------------------------

  Future<List<Map<String, dynamic>>> samples() async =>
      [for (final s in await _get('/samples') as List) Map<String, dynamic>.from(s as Map)];

  Future<List<Map<String, dynamic>>> cases() async =>
      [for (final s in await _get('/cases') as List) Map<String, dynamic>.from(s as Map)];

  Future<Map<String, dynamic>> caseSnapshot(String caseId) async =>
      Map<String, dynamic>.from(await _get('/cases/$caseId') as Map);

  Future<Map<String, dynamic>> startRun({
    String? sample,
    List<int>? fileBytes,
    String? fileName,
    String? caseId,
    bool includeSummary = true,
    bool includeTamper = true,
    bool auto = false,
    int paceMs = 900,
  }) async {
    final request = http.MultipartRequest('POST', _uri('/runs'));
    if (fileBytes != null) {
      request.files.add(http.MultipartFile.fromBytes('file', fileBytes, filename: fileName));
    } else if (sample != null) {
      request.fields['sample'] = sample;
    }
    if (caseId != null && caseId.isNotEmpty) request.fields['case_id'] = caseId;
    request.fields['include_summary'] = '$includeSummary';
    request.fields['include_tamper'] = '$includeTamper';
    request.fields['mode'] = auto ? 'auto' : 'step';
    request.fields['pace_ms'] = '$paceMs';
    final streamed = await _http.send(request).timeout(const Duration(minutes: 2));
    final body = _decode(await http.Response.fromStream(streamed));
    return Map<String, dynamic>.from(body as Map);
  }

  /// next | auto | pause | stop | repeat (with [step]).
  Future<Map<String, dynamic>> control(String action, {String? step}) async {
    final r = run;
    if (r == null || offline) throw const InspectorException(0, 'No live run selected.');
    final body = await _post('/runs/${r.id}/$action', step == null ? null : {'step': step});
    return Map<String, dynamic>.from(body as Map);
  }

  Future<List<Map<String, dynamic>>> loadSuites() async {
    tests.suites = [for (final s in await _get('/tests') as List) Map<String, dynamic>.from(s as Map)];
    notifyListeners();
    return tests.suites;
  }

  Future<void> runSuite(String suite) async => _post('/tests/$suite');

  /// The recording format of the original page, so recordings stay interchangeable.
  Future<Map<String, dynamic>> exportRun() async {
    final r = run;
    if (r == null) throw const InspectorException(0, 'No run selected.');
    if (offline) {
      return {
        'format': 'fardnama-inspector-recording',
        'version': 1,
        'run': r.meta,
        'steps': [for (final s in steps) s.toJson()],
        'events': r.events,
      };
    }
    return Map<String, dynamic>.from(await _get('/runs/${r.id}/export') as Map);
  }

  /// Replays a recording without the backend.
  void openRecording(Map<String, dynamic> rec) {
    if (rec['format'] != 'fardnama-inspector-recording') {
      throw const InspectorException(0, 'That file is not an inspector recording.');
    }
    _stopTimers();
    connection = Connection.offline;
    steps = [for (final s in rec['steps'] as List) StepInfo.fromJson(Map<String, dynamic>.from(s as Map))];
    runs.clear();
    runOrder.clear();
    terminal.clear();
    final meta = Map<String, dynamic>.from(rec['run'] as Map);
    meta['id'] = 'rec-${meta['id']}';
    final r = RunState(meta);
    runs[r.id] = r;
    runOrder.add(r.id);
    for (final e in rec['events'] as List) {
      final ev = Map<String, dynamic>.from(e as Map);
      r.apply(ev);
      if (ev['kind'] == 'log') _term(TermLine(_int(ev['t']), '${ev['tag']}', '${ev['text']}', 'run'));
    }
    r.status = const {'failed', 'stopped'}.contains(meta['status']) ? '${meta['status']}' : 'done';
    r.stepStatus = {
      for (final e in ((meta['step_status'] as Map?) ?? const {}).entries) '${e.key}': '${e.value}'
    };
    selectedRunId = r.id;
    notifyListeners();
  }

  static int _int(Object? v) => v is num ? v.toInt() : 0;
}
