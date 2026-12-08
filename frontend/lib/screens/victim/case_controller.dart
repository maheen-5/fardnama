import 'dart:async';

import 'package:crypto/crypto.dart';
import 'package:flutter/foundation.dart';

import '../../api/api_client.dart';
import '../../api/models.dart';

/// A file chosen for upload (bytes are read in the browser).
class PendingFile {
  const PendingFile(this.name, this.bytes);

  final String name;
  final List<int> bytes;
}

/// One upload made in this browser session. The server never stores the
/// original file name, so it is only known here.
class UploadEntry {
  UploadEntry(this.name, this.result);

  final String name;
  final UploadResult result;
  final DateTime at = DateTime.now();
}

class UploadFailure {
  const UploadFailure(this.name, this.error);

  final String name;
  final Object error;
}

/// Result of the "verify a file" tool.
class VerifyMatch {
  const VerifyMatch(this.filename, this.sha256, this.item);

  final String filename;
  final String sha256;

  /// The stored item with the same SHA-256, or null if nothing matches.
  final EvidenceItem? item;
}

/// Everything the victim screens show about the current case.
class CaseController extends ChangeNotifier {
  CaseController(this.api, {this.summaryPollInterval = const Duration(seconds: 5)});

  final ApiClient api;
  final Duration summaryPollInterval;

  static const imageExtensions = ['png', 'jpg', 'jpeg', 'webp', 'bmp', 'tif', 'tiff'];
  static const allowedExtensions = [...imageExtensions, 'pdf', 'txt', 'docx'];
  static const maxUploadBytes = 10 * 1024 * 1024;
  static const maxTextChars = 20000;

  bool _disposed = false;

  PublicHealth? health;

  List<CaseSummary> cases = const [];
  bool casesLoading = false;
  Object? casesError;

  String? caseId;
  CaseOverview? overview;
  bool overviewLoading = false;
  Object? overviewError;

  final List<UploadEntry> uploads = [];
  bool uploading = false;
  String? uploadingName;
  List<UploadFailure> uploadFailures = const [];

  /// How many items the last upload batch added (0 before any upload).
  int lastBatchCount = 0;

  List<TimelineEntry>? timeline;
  bool timelineLoading = false;
  Object? timelineError;

  SummaryJob summary = SummaryJob.none;
  bool summaryLoading = false;
  Object? summaryError;
  Timer? _summaryTimer;

  ReportInfo? report;
  bool reportBusy = false;
  Object? reportError;

  VerifyMatch? verifyResult;

  bool get usesIpfs => health?.usesIpfs ?? true;

  void _notify() {
    if (!_disposed) notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    _summaryTimer?.cancel();
    super.dispose();
  }

  /// Load server status and my cases; open the newest case if there is one.
  Future<void> init() async {
    unawaited(_loadHealth());
    await loadCases();
    if (caseId == null && cases.isNotEmpty) await openCase(cases.first.caseId);
  }

  Future<void> _loadHealth() async {
    try {
      health = await api.health();
      _notify();
    } on ApiError {
      // The banner on each step explains network problems; health is optional.
    }
  }

  Future<void> loadCases() async {
    casesLoading = true;
    casesError = null;
    _notify();
    try {
      cases = await api.myCases();
    } catch (error) {
      casesError = error;
    } finally {
      casesLoading = false;
      _notify();
    }
  }

  void _resetCaseState() {
    _summaryTimer?.cancel();
    overview = null;
    overviewError = null;
    timeline = null;
    timelineError = null;
    summary = SummaryJob.none;
    summaryError = null;
    report = null;
    reportError = null;
    verifyResult = null;
  }

  Future<void> openCase(String id) async {
    caseId = id;
    _resetCaseState();
    _notify();
    await Future.wait([refreshOverview(), loadSummary()]);
  }

  /// The next upload starts a new case.
  void startNewCase() {
    caseId = null;
    uploads.clear();
    uploadFailures = const [];
    lastBatchCount = 0;
    _resetCaseState();
    _notify();
  }

  Future<void> refreshOverview() async {
    final id = caseId;
    if (id == null) return;
    overviewLoading = true;
    overviewError = null;
    _notify();
    try {
      overview = await api.caseOverview(id);
    } catch (error) {
      overviewError = error;
    } finally {
      overviewLoading = false;
      _notify();
    }
  }

  /// Upload every file, then the pasted text, into the current case (the
  /// first upload creates it). Stops nothing on a single failure.
  Future<void> upload(List<PendingFile> files, String pastedText, {required bool consent}) async {
    uploading = true;
    final before = uploads.length;
    final failures = <UploadFailure>[];
    _notify();
    Future<void> run(String name, Future<UploadResult> Function() call) async {
      uploadingName = name;
      _notify();
      try {
        final result = await call();
        caseId = result.caseId;
        uploads.add(UploadEntry(name, result));
      } catch (error) {
        failures.add(UploadFailure(name, error));
      }
    }

    for (final file in files) {
      await run(file.name, () => api.uploadFile(
          bytes: file.bytes, filename: file.name, consent: consent, caseId: caseId));
    }
    if (pastedText.trim().isNotEmpty) {
      await run('pasted-text.txt',
          () => api.submitText(text: pastedText, consent: consent, caseId: caseId));
    }
    uploading = false;
    uploadingName = null;
    uploadFailures = failures;
    lastBatchCount = uploads.length - before;
    timeline = null;
    report = null;
    _notify();
    if (caseId != null) {
      await Future.wait([refreshOverview(), loadCases()]);
    }
  }

  Future<void> loadTimeline() async {
    final id = caseId;
    if (id == null) return;
    timelineLoading = true;
    timelineError = null;
    _notify();
    try {
      timeline = await api.timeline(id);
    } catch (error) {
      timelineError = error;
    } finally {
      timelineLoading = false;
      _notify();
    }
  }

  // ---- SLM summary: POST, then GET every few seconds while pending ------------

  Future<void> loadSummary() async {
    final id = caseId;
    if (id == null) return;
    try {
      summary = await api.summary(id);
      summaryError = null;
      if (summary.isPending) _schedulePoll(id);
    } catch (error) {
      summaryError = error;
    }
    _notify();
  }

  Future<void> requestSummary() async {
    final id = caseId;
    if (id == null) return;
    summaryLoading = true;
    summaryError = null;
    _notify();
    try {
      summary = await api.requestSummary(id);
      if (summary.isPending) _schedulePoll(id);
    } catch (error) {
      summaryError = error;
    } finally {
      summaryLoading = false;
      _notify();
    }
  }

  void _schedulePoll(String id) {
    _summaryTimer?.cancel();
    _summaryTimer = Timer(summaryPollInterval, () async {
      if (_disposed || caseId != id) return;
      await loadSummary();
    });
  }

  // ---- report -----------------------------------------------------------------

  Future<void> generateReport({required bool includeText}) async {
    final id = caseId;
    if (id == null) return;
    reportBusy = true;
    reportError = null;
    _notify();
    try {
      report = await api.createReport(id, includeText: includeText);
      timeline = null; // the REPORT event was added
    } catch (error) {
      reportError = error;
    } finally {
      reportBusy = false;
      _notify();
    }
  }

  Future<List<int>> downloadReport() => api.downloadReport(caseId!);

  Future<List<int>> elaPanel(EvidenceItem item) => api.elaPanel(caseId!, item.evidenceId);

  // ---- vault ------------------------------------------------------------------

  /// SHA-256 of [bytes], computed here in the browser, compared with every
  /// stored item of the case.
  VerifyMatch verifyFile(String filename, List<int> bytes) {
    final digest = sha256.convert(bytes).toString();
    EvidenceItem? match;
    for (final item in overview?.items ?? const <EvidenceItem>[]) {
      if (item.sha256 == digest || item.sha256Copy == digest) {
        match = item;
        break;
      }
    }
    verifyResult = VerifyMatch(filename, digest, match);
    _notify();
    return verifyResult!;
  }

  /// Crypto-shred the current case on the server.
  Future<void> deleteCurrentCase() async {
    final id = caseId;
    if (id == null) return;
    await api.deleteCase(id);
    startNewCase();
    await loadCases();
  }

  /// The original file name for an item, if it was uploaded in this session.
  String? nameFor(String evidenceId) {
    for (final entry in uploads) {
      if (entry.result.evidenceId == evidenceId) return entry.name;
    }
    return null;
  }
}
