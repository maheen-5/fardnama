import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import 'models.dart';
import 'platform/http_client.dart';

/// The API base URL: `--dart-define=API_BASE_URL=...`, default localhost:8000.
const String apiBaseUrl = String.fromEnvironment(
  'API_BASE_URL',
  defaultValue: 'http://localhost:8000',
);

/// What went wrong, in terms the UI can explain without showing raw errors.
enum ApiErrorKind {
  network,
  unauthorized,
  forbidden,
  notFound,
  conflict,
  tooLarge,
  unsupported,
  rateLimited,
  unavailable,
  invalid,
  server,
}

class ApiError implements Exception {
  const ApiError(this.kind, {this.status, this.detail});

  final ApiErrorKind kind;
  final int? status;

  /// The server's own message (FastAPI `detail`), written for users.
  final String? detail;

  static ApiErrorKind kindFor(int status) => switch (status) {
        400 || 422 => ApiErrorKind.invalid,
        401 => ApiErrorKind.unauthorized,
        403 => ApiErrorKind.forbidden,
        404 => ApiErrorKind.notFound,
        409 => ApiErrorKind.conflict,
        413 => ApiErrorKind.tooLarge,
        415 => ApiErrorKind.unsupported,
        429 => ApiErrorKind.rateLimited,
        502 || 503 || 504 => ApiErrorKind.unavailable,
        _ => ApiErrorKind.server,
      };

  @override
  String toString() => 'ApiError(${kind.name}, $status)';
}

/// Typed client for every endpoint. Keeps the access token in memory only.
///
/// A 401 on a protected call triggers ONE silent refresh (the refresh token is
/// an HttpOnly cookie on web, or kept in memory on other platforms) and one
/// retry; if that fails, [onSessionExpired] is called.
class ApiClient {
  ApiClient({String? baseUrl, http.Client? httpClient, bool? cookiesByBrowser})
      : baseUrl = (baseUrl ?? apiBaseUrl).replaceFirst(RegExp(r'/+$'), ''),
        _http = httpClient ?? createHttpClient(),
        _browserCookies = cookiesByBrowser ?? browserHandlesCookies;

  final String baseUrl;
  final http.Client _http;
  final bool _browserCookies;

  String? accessToken;
  String? _refreshToken; // non-web only, memory only
  Future<AuthSession?>? _refreshing;

  /// Called when the session cannot be renewed (the user must sign in again).
  void Function()? onSessionExpired;

  /// Called after a silent refresh with the renewed session.
  void Function(AuthSession session)? onSessionRefreshed;

  static const _timeout = Duration(seconds: 45);
  static const _uploadTimeout = Duration(minutes: 3);

  Uri _uri(String path) => Uri.parse('$baseUrl$path');

  // ---- transport --------------------------------------------------------------

  Future<http.Response> _send(
    http.BaseRequest Function() build, {
    bool auth = true,
    bool retry = true,
    Duration timeout = _timeout,
  }) async {
    final request = build();
    if (auth && accessToken != null) {
      request.headers['Authorization'] = 'Bearer $accessToken';
    }
    http.Response response;
    try {
      final streamed = await _http.send(request).timeout(timeout);
      response = await http.Response.fromStream(streamed).timeout(timeout);
    } on TimeoutException {
      throw const ApiError(ApiErrorKind.network, detail: 'timeout');
    } on http.ClientException {
      throw const ApiError(ApiErrorKind.network);
    }
    if (response.statusCode == 401 && auth && retry) {
      final renewed = await refreshSession();
      if (renewed != null) {
        return _send(build, auth: auth, retry: false, timeout: timeout);
      }
      onSessionExpired?.call();
    }
    return response;
  }

  http.Request _json(String method, String path, [Object? body]) {
    final request = http.Request(method, _uri(path));
    if (body != null) {
      request.headers['Content-Type'] = 'application/json';
      request.body = jsonEncode(body);
    }
    return request;
  }

  Map<String, dynamic> _decode(http.Response response) {
    _check(response);
    if (response.body.isEmpty) return const {};
    final decoded = jsonDecode(utf8.decode(response.bodyBytes));
    return decoded is Map<String, dynamic> ? decoded : {'items': decoded};
  }

  void _check(http.Response response) {
    final status = response.statusCode;
    if (status >= 200 && status < 300) return;
    throw ApiError(ApiError.kindFor(status),
        status: status, detail: _detail(response));
  }

  String? _detail(http.Response response) {
    try {
      final body = jsonDecode(utf8.decode(response.bodyBytes));
      if (body is Map && body['detail'] is String) return body['detail'] as String;
    } on FormatException {
      return null;
    }
    return null;
  }

  void _captureRefreshCookie(http.Response response) {
    if (_browserCookies) return;
    final header = response.headers['set-cookie'];
    if (header == null) return;
    final match = RegExp(r'fardnama_refresh=([^;,]*)').firstMatch(header);
    if (match != null) {
      final value = match.group(1)!;
      _refreshToken = value.isEmpty || value == '""' ? null : value;
    }
  }

  // ---- public -----------------------------------------------------------------

  Future<PublicHealth> health() async {
    final response = await _send(() => _json('GET', '/health'), auth: false);
    return PublicHealth.fromJson(_decode(response));
  }

  // ---- auth -------------------------------------------------------------------

  Future<AuthSession> _startSession(String path, String email, String password) async {
    final response = await _send(
      () => _json('POST', path, {'email': email, 'password': password}),
      auth: false,
    );
    final session = AuthSession.fromJson(_decode(response));
    _captureRefreshCookie(response);
    accessToken = session.accessToken;
    return session;
  }

  Future<AuthSession> login(String email, String password) =>
      _startSession('/api/auth/login', email, password);

  Future<AuthSession> signup(String email, String password) =>
      _startSession('/api/auth/signup', email, password);

  /// Exchange the refresh cookie for a new access token. Concurrent callers
  /// share one request. Returns null when the session cannot be renewed.
  Future<AuthSession?> refreshSession() {
    return _refreshing ??= _doRefresh().whenComplete(() => _refreshing = null);
  }

  Future<AuthSession?> _doRefresh() async {
    if (!_browserCookies && _refreshToken == null) return null;
    try {
      final response = await _send(() {
        final request = _json('POST', '/api/auth/refresh');
        if (!_browserCookies && _refreshToken != null) {
          request.headers['Cookie'] = 'fardnama_refresh=$_refreshToken';
        }
        return request;
      }, auth: false);
      if (response.statusCode != 200) {
        accessToken = null;
        _refreshToken = null;
        return null;
      }
      final session = AuthSession.fromJson(_decode(response));
      _captureRefreshCookie(response);
      accessToken = session.accessToken;
      onSessionRefreshed?.call(session);
      return session;
    } on ApiError {
      return null;
    }
  }

  Future<void> logout() async {
    try {
      final response =
          await _send(() => _json('POST', '/api/auth/logout'), retry: false);
      _captureRefreshCookie(response);
    } on ApiError {
      // Signing out locally still works when the server cannot be reached.
    } finally {
      accessToken = null;
      _refreshToken = null;
    }
  }

  // ---- evidence ---------------------------------------------------------------

  Future<UploadResult> uploadFile({
    required List<int> bytes,
    required String filename,
    required bool consent,
    String? caseId,
  }) async {
    final response = await _send(() {
      final request = http.MultipartRequest('POST', _uri('/api/evidence/upload'))
        ..fields['consent'] = consent ? 'true' : 'false'
        ..files.add(http.MultipartFile.fromBytes('file', bytes, filename: filename));
      if (caseId != null) request.fields['case_id'] = caseId;
      return request;
    }, timeout: _uploadTimeout);
    return UploadResult.fromJson(_decode(response));
  }

  Future<UploadResult> submitText({
    required String text,
    required bool consent,
    String? caseId,
  }) async {
    final response = await _send(
      () => _json('POST', '/api/evidence/text', {
        'text': text,
        'consent': consent,
        if (caseId != null) 'case_id': caseId,
      }),
      timeout: _uploadTimeout,
    );
    return UploadResult.fromJson(_decode(response));
  }

  // ---- cases ------------------------------------------------------------------

  Future<List<CaseSummary>> myCases() async {
    final body = _decode(await _send(() => _json('GET', '/api/cases')));
    return [
      for (final c in (body['cases'] as List? ?? const []))
        CaseSummary.fromJson(c as Map<String, dynamic>),
    ];
  }

  Future<CaseOverview> caseOverview(String caseId) async =>
      CaseOverview.fromJson(
          _decode(await _send(() => _json('GET', '/api/cases/$caseId'))));

  Future<void> deleteCase(String caseId) async =>
      _decode(await _send(() => _json('DELETE', '/api/cases/$caseId')));

  Future<List<int>> elaPanel(String caseId, String evidenceId) async {
    final response = await _send(
        () => _json('GET', '/api/cases/$caseId/evidence/$evidenceId/ela'));
    _check(response);
    return response.bodyBytes;
  }

  Future<List<TimelineEntry>> timeline(String caseId) async {
    final body =
        _decode(await _send(() => _json('GET', '/api/cases/$caseId/timeline')));
    return [
      for (final e in (body['entries'] as List? ?? const []))
        TimelineEntry.fromJson(e as Map<String, dynamic>),
    ];
  }

  Future<SummaryJob> requestSummary(String caseId) async => SummaryJob.fromJson(
      _decode(await _send(() => _json('POST', '/api/cases/$caseId/summary'))));

  /// The summary job or stored summary; [SummaryJob.none] if never requested.
  Future<SummaryJob> summary(String caseId) async {
    final response = await _send(() => _json('GET', '/api/cases/$caseId/summary'));
    if (response.statusCode == 404) return SummaryJob.none;
    return SummaryJob.fromJson(_decode(response));
  }

  Future<ReportInfo> createReport(String caseId, {required bool includeText}) async =>
      ReportInfo.fromJson(_decode(await _send(
        () => _json('POST', '/api/cases/$caseId/report',
            {'consent': true, 'include_text': includeText}),
        timeout: _uploadTimeout,
      )));

  Future<List<int>> downloadReport(String caseId) async {
    final response =
        await _send(() => _json('GET', '/api/cases/$caseId/report'));
    _check(response);
    return response.bodyBytes;
  }

  // ---- admin ------------------------------------------------------------------

  Future<AdminHealth> adminHealth() async => AdminHealth.fromJson(
      _decode(await _send(() => _json('GET', '/api/admin/health'))));

  Future<List<AdminCase>> adminCases() async {
    final body = _decode(await _send(() => _json('GET', '/api/admin/cases')));
    return [
      for (final c in (body['cases'] as List? ?? const []))
        AdminCase.fromJson(c as Map<String, dynamic>),
    ];
  }

  Future<CasePipeline> casePipeline(String caseId) async => CasePipeline.fromJson(
      _decode(await _send(() => _json('GET', '/api/admin/cases/$caseId/pipeline'))));

  Future<VerifyResult> verifyLedger(String caseId) async => VerifyResult.fromJson(
      _decode(await _send(() => _json('POST', '/api/admin/cases/$caseId/verify'))));

  Future<VerifyResult> verifyChain(String caseId) async => VerifyResult.fromJson(
      _decode(await _send(
          () => _json('POST', '/api/admin/cases/$caseId/verify-chain'))));
}
