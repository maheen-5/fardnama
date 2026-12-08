// Typed models for every FardNama API response the app uses.
//
// Parsing is lenient: a missing optional field becomes null or a safe default,
// so a newer backend that adds fields never breaks the app.

Map<String, dynamic> _map(Object? value) =>
    value is Map<String, dynamic> ? value : const <String, dynamic>{};

List<dynamic> _list(Object? value) => value is List ? value : const [];

String? _str(Object? value) => value?.toString();

int _int(Object? value, [int fallback = 0]) =>
    value is num ? value.toInt() : int.tryParse('$value') ?? fallback;

double? _double(Object? value) => value is num ? value.toDouble() : null;

bool _bool(Object? value) => value == true;

DateTime? _date(Object? value) =>
    value == null ? null : DateTime.tryParse(value.toString())?.toLocal();

// ---- auth ---------------------------------------------------------------------

class UserInfo {
  const UserInfo({required this.id, required this.email, required this.role});

  final String id;
  final String email;
  final String role;

  bool get isAdmin => role == 'admin';

  factory UserInfo.fromJson(Map<String, dynamic> json) => UserInfo(
        id: _str(json['id']) ?? '',
        email: _str(json['email']) ?? '',
        role: _str(json['role']) ?? 'victim',
      );
}

class AuthSession {
  const AuthSession({required this.accessToken, required this.user});

  final String accessToken;
  final UserInfo user;

  factory AuthSession.fromJson(Map<String, dynamic> json) => AuthSession(
        accessToken: _str(json['access_token']) ?? '',
        user: UserInfo.fromJson(_map(json['user'])),
      );
}

class PublicHealth {
  const PublicHealth({
    required this.ocr,
    required this.classifierLoaded,
    required this.database,
    required this.storage,
    required this.anchoring,
  });

  final String ocr;
  final bool classifierLoaded;
  final String database;
  final String storage;
  final String anchoring;

  bool get anchoringEnabled => anchoring == 'configured';
  bool get usesIpfs => storage == 'ipfs';

  factory PublicHealth.fromJson(Map<String, dynamic> json) => PublicHealth(
        ocr: _str(json['ocr']) ?? 'unavailable',
        classifierLoaded: _bool(json['classifier_loaded']),
        database: _str(json['database']) ?? 'error',
        storage: _str(json['storage']) ?? 'unavailable',
        anchoring: _str(json['anchoring']) ?? 'disabled',
      );
}

// ---- evidence -----------------------------------------------------------------

class Classification {
  const Classification({
    required this.status,
    this.label,
    this.confidence,
    this.lowConfidence = false,
    this.language,
    this.doxxing = false,
    this.doxxingTypes = const [],
  });

  final String status;
  final String? label;
  final double? confidence;
  final bool lowConfidence;
  final String? language;
  final bool doxxing;
  final List<String> doxxingTypes;

  bool get isOk => status == 'ok' && label != null;

  factory Classification.fromJson(Map<String, dynamic> json) => Classification(
        status: _str(json['status']) ?? 'not_run',
        label: _str(json['label']),
        confidence: _double(json['confidence']),
        lowConfidence: _bool(json['low_confidence']),
        language: _str(json['language']),
        doxxing: _bool(json['doxxing_detected']),
        doxxingTypes: [for (final t in _list(json['doxxing_types'])) '$t'],
      );
}

class Forensics {
  const Forensics({
    required this.status,
    this.phash,
    this.similarCount = 0,
    this.similarItems = const [],
    this.elaAvailable = false,
    this.elaMeanError,
    this.elaP99Error,
  });

  final String status;
  final String? phash;
  final int similarCount;
  final List<int> similarItems;
  final bool elaAvailable;
  final double? elaMeanError;
  final double? elaP99Error;

  factory Forensics.fromJson(Map<String, dynamic> json) {
    final items = [for (final n in _list(json['similar_items'])) _int(n)];
    return Forensics(
      status: _str(json['status']) ?? 'not_applicable',
      phash: _str(json['phash']),
      similarCount: json.containsKey('similar_evidence')
          ? _int(json['similar_evidence'])
          : items.length,
      similarItems: items,
      elaAvailable: _bool(json['ela_available']),
      elaMeanError: _double(json['ela_mean_error']),
      elaP99Error: _double(json['ela_p99_error']),
    );
  }
}

class SeverityBrief {
  const SeverityBrief({this.level, required this.status, this.provisional = false});

  final String? level;
  final String status;
  final bool provisional;

  factory SeverityBrief.fromJson(Map<String, dynamic> json) => SeverityBrief(
        level: _str(json['level']),
        status: _str(json['status']) ?? 'incomplete',
        provisional: _bool(json['provisional']),
      );
}

class LedgerInfo {
  const LedgerInfo({required this.events, this.root, required this.verified});

  final int events;
  final String? root;
  final bool verified;

  factory LedgerInfo.fromJson(Map<String, dynamic> json) => LedgerInfo(
        events: _int(json['events']),
        root: _str(json['root'] ?? json['latest_root']),
        verified: _bool(json['verified']),
      );
}

class AnchorInfo {
  const AnchorInfo({required this.status, this.txHash, this.blockNumber});

  final String status; // anchored | pending | disabled
  final String? txHash;
  final int? blockNumber;

  factory AnchorInfo.fromJson(Map<String, dynamic> json) => AnchorInfo(
        status: _str(json['status']) ?? 'disabled',
        txHash: _str(json['tx_hash']),
        blockNumber:
            json['block_number'] == null ? null : _int(json['block_number']),
      );
}

class UploadResult {
  const UploadResult({
    required this.caseId,
    required this.evidenceId,
    required this.filename,
    required this.sizeBytes,
    required this.sha256,
    required this.sha256Copy,
    required this.ocrStatus,
    required this.classification,
    required this.forensics,
    required this.severity,
    required this.ledger,
    required this.anchor,
  });

  final String caseId;
  final String evidenceId;
  final String filename;
  final int sizeBytes;
  final String sha256;
  final String sha256Copy;
  final String ocrStatus;
  final Classification classification;
  final Forensics forensics;
  final SeverityBrief severity;
  final LedgerInfo ledger;
  final AnchorInfo anchor;

  factory UploadResult.fromJson(Map<String, dynamic> json) => UploadResult(
        caseId: _str(json['case_id']) ?? '',
        evidenceId: _str(json['evidence_id']) ?? '',
        filename: _str(json['filename']) ?? '',
        sizeBytes: _int(json['size_bytes']),
        sha256: _str(json['sha256']) ?? '',
        sha256Copy: _str(json['sha256_copy']) ?? '',
        ocrStatus: _str(json['ocr_status']) ?? 'not_applicable',
        classification: Classification.fromJson(_map(json['classification'])),
        forensics: Forensics.fromJson(_map(json['forensics'])),
        severity: SeverityBrief.fromJson(_map(json['severity'])),
        ledger: LedgerInfo.fromJson(_map(json['ledger'])),
        anchor: AnchorInfo.fromJson(_map(json['anchor'])),
      );
}

// ---- cases --------------------------------------------------------------------

class CaseSummary {
  const CaseSummary({
    required this.caseId,
    this.createdAt,
    required this.itemCount,
    this.severityLevel,
    required this.anchor,
  });

  final String caseId;
  final DateTime? createdAt;
  final int itemCount;
  final String? severityLevel;
  final AnchorInfo anchor;

  factory CaseSummary.fromJson(Map<String, dynamic> json) => CaseSummary(
        caseId: _str(json['case_id']) ?? '',
        createdAt: _date(json['created_at']),
        itemCount: _int(json['item_count']),
        severityLevel: _str(json['severity_level']),
        anchor: AnchorInfo.fromJson(_map(json['anchor'])),
      );
}

class EvidenceItem {
  const EvidenceItem({
    required this.itemNumber,
    required this.evidenceId,
    required this.type,
    required this.extension,
    required this.sizeBytes,
    this.createdAt,
    required this.sha256,
    required this.sha256Copy,
    required this.ocrStatus,
    required this.classification,
    required this.forensics,
  });

  final int itemNumber;
  final String evidenceId;
  final String type;
  final String extension;
  final int sizeBytes;
  final DateTime? createdAt;
  final String sha256;
  final String sha256Copy;
  final String ocrStatus;
  final Classification classification;
  final Forensics forensics;

  factory EvidenceItem.fromJson(Map<String, dynamic> json) => EvidenceItem(
        itemNumber: _int(json['item_number']),
        evidenceId: _str(json['evidence_id']) ?? '',
        type: _str(json['type']) ?? 'file',
        extension: _str(json['extension']) ?? '',
        sizeBytes: _int(json['size_bytes']),
        createdAt: _date(json['created_at']),
        sha256: _str(json['sha256']) ?? '',
        sha256Copy: _str(json['sha256_copy']) ?? '',
        ocrStatus: _str(json['ocr_status']) ?? 'not_run',
        classification: Classification.fromJson(_map(json['classification'])),
        forensics: Forensics.fromJson(_map(json['forensics'])),
      );
}

class SeverityDetail {
  const SeverityDetail({
    this.level,
    required this.status,
    this.provisional = false,
    this.possibleLevel,
    this.rationale = const [],
    this.factors = const [],
    this.reviewCount = 0,
    this.limits = const [],
    this.disclaimer,
  });

  final String? level;
  final String status;
  final bool provisional;
  final String? possibleLevel;
  final List<String> rationale;
  final List<String> factors;
  final int reviewCount;
  final List<String> limits;
  final String? disclaimer;

  factory SeverityDetail.fromJson(Map<String, dynamic> json) => SeverityDetail(
        level: _str(json['level']),
        status: _str(json['status']) ?? 'incomplete',
        provisional: _bool(json['provisional']),
        possibleLevel: _str(json['possible_level']),
        rationale: [for (final r in _list(json['rationale'])) '$r'],
        factors: [for (final f in _list(json['factors'])) '$f'],
        reviewCount: _list(json['review_items']).length,
        limits: [for (final l in _list(json['limits'])) '$l'],
        disclaimer: _str(json['disclaimer']),
      );
}

class CaseOverview {
  const CaseOverview({
    required this.caseId,
    this.createdAt,
    required this.items,
    this.severity,
    required this.ledger,
    required this.anchor,
  });

  final String caseId;
  final DateTime? createdAt;
  final List<EvidenceItem> items;
  final SeverityDetail? severity;
  final LedgerInfo ledger;
  final AnchorInfo anchor;

  factory CaseOverview.fromJson(Map<String, dynamic> json) => CaseOverview(
        caseId: _str(json['case_id']) ?? '',
        createdAt: _date(json['created_at']),
        items: [
          for (final i in _list(json['items'])) EvidenceItem.fromJson(_map(i)),
        ],
        severity: json['severity'] == null
            ? null
            : SeverityDetail.fromJson(_map(json['severity'])),
        ledger: LedgerInfo.fromJson(_map(json['ledger'])),
        anchor: AnchorInfo.fromJson(_map(json['anchor'])),
      );
}

class TimelineEntry {
  const TimelineEntry({
    required this.position,
    this.timestamp,
    required this.caseLevel,
    this.itemNumber,
    required this.stage,
    required this.description,
    required this.outputHash,
  });

  final int position;
  final DateTime? timestamp;
  final bool caseLevel;
  final int? itemNumber;
  final String stage;
  final String description;
  final String outputHash;

  factory TimelineEntry.fromJson(Map<String, dynamic> json) => TimelineEntry(
        position: _int(json['position']),
        timestamp: _date(json['timestamp']),
        caseLevel: _bool(json['case_level']),
        itemNumber:
            json['item_number'] == null ? null : _int(json['item_number']),
        stage: _str(json['stage']) ?? '',
        description: _str(json['description']) ?? '',
        outputHash: _str(json['output_hash']) ?? '',
      );
}

class SummaryJob {
  const SummaryJob({
    required this.status,
    this.summary,
    this.missingInfo = const [],
    this.disclaimer,
    this.error,
  });

  final String status; // pending | ready | failed | none
  final String? summary;
  final List<String> missingInfo;
  final String? disclaimer;
  final String? error;

  static const none = SummaryJob(status: 'none');

  bool get isPending => status == 'pending';

  factory SummaryJob.fromJson(Map<String, dynamic> json) => SummaryJob(
        status: _str(json['status']) ?? 'failed',
        summary: _str(json['summary']),
        missingInfo: [for (final m in _list(json['missing_info'])) '$m'],
        disclaimer: _str(json['disclaimer']),
        error: _str(json['error']),
      );
}

class ReportInfo {
  const ReportInfo({
    required this.sha256,
    required this.sizeBytes,
    this.generatedAt,
    this.severityLevel,
    required this.textIncluded,
    this.disclaimer,
  });

  final String sha256;
  final int sizeBytes;
  final DateTime? generatedAt;
  final String? severityLevel;
  final bool textIncluded;
  final String? disclaimer;

  factory ReportInfo.fromJson(Map<String, dynamic> json) => ReportInfo(
        sha256: _str(json['report_sha256']) ?? '',
        sizeBytes: _int(json['size_bytes']),
        generatedAt: _date(json['generated_at']),
        severityLevel: _str(json['severity_level']),
        textIncluded: _bool(json['text_included']),
        disclaimer: _str(json['disclaimer']),
      );
}

// ---- admin --------------------------------------------------------------------

class HealthTile {
  const HealthTile({required this.name, required this.ok, required this.details});

  final String name;
  final bool ok;
  final Map<String, dynamic> details;

  String? get detail => _str(details['detail']);
}

class AdminHealth {
  const AdminHealth(this.tiles);

  final List<HealthTile> tiles;

  static const order = ['database', 'ipfs', 'chain', 'ocr', 'classifier', 'slm'];

  factory AdminHealth.fromJson(Map<String, dynamic> json) => AdminHealth([
        for (final name in order)
          if (json[name] is Map)
            HealthTile(
              name: name,
              ok: _bool(_map(json[name])['ok']),
              details: _map(json[name]),
            ),
      ]);
}

class AdminCase {
  const AdminCase({
    required this.caseId,
    this.owner,
    this.createdAt,
    required this.itemCount,
    required this.eventCount,
    this.lastEventMs,
    this.severityLevel,
    this.latestRoot,
    required this.anchor,
  });

  final String caseId;
  final String? owner;
  final DateTime? createdAt;
  final int itemCount;
  final int eventCount;
  final int? lastEventMs;
  final String? severityLevel;
  final String? latestRoot;
  final AnchorInfo anchor;

  factory AdminCase.fromJson(Map<String, dynamic> json) => AdminCase(
        caseId: _str(json['case_id']) ?? '',
        owner: _str(json['owner']),
        createdAt: _date(json['created_at']),
        itemCount: _int(json['item_count']),
        eventCount: _int(json['event_count']),
        lastEventMs:
            json['last_event_ms'] == null ? null : _int(json['last_event_ms']),
        severityLevel: _str(json['severity_level']),
        latestRoot: _str(json['latest_root']),
        anchor: AnchorInfo.fromJson(_map(json['anchor'])),
      );
}

class CustodyEvent {
  const CustodyEvent({
    required this.seq,
    required this.stage,
    required this.subject,
    required this.timestampMs,
    required this.outputHash,
    required this.prevEntryHash,
    required this.entryHash,
  });

  final int seq;
  final String stage;
  final String subject;
  final int timestampMs;
  final String outputHash;
  final String prevEntryHash;
  final String entryHash;

  DateTime get time =>
      DateTime.fromMillisecondsSinceEpoch(timestampMs, isUtc: true).toLocal();

  factory CustodyEvent.fromJson(Map<String, dynamic> json) => CustodyEvent(
        seq: _int(json['case_seq']),
        stage: _str(json['stage']) ?? '',
        subject: _str(json['subject']) ?? '',
        timestampMs: _int(json['timestamp_ms']),
        outputHash: _str(json['output_hash']) ?? '',
        prevEntryHash: _str(json['prev_entry_hash']) ?? '',
        entryHash: _str(json['entry_hash']) ?? '',
      );
}

class StoredObject {
  const StoredObject({
    required this.label,
    required this.subject,
    required this.cid,
    required this.sizeBytes,
  });

  final String label;
  final String subject;
  final String cid;
  final int sizeBytes;
}

class RootRecord {
  const RootRecord({
    required this.index,
    required this.root,
    required this.eventCount,
    this.txHash,
    this.blockNumber,
  });

  final int index;
  final String root;
  final int eventCount;
  final String? txHash;
  final int? blockNumber;

  factory RootRecord.fromJson(Map<String, dynamic> json) => RootRecord(
        index: _int(json['index']),
        root: _str(json['root']) ?? '',
        eventCount: _int(json['event_count']),
        txHash: _str(json['tx_hash']),
        blockNumber:
            json['block_number'] == null ? null : _int(json['block_number']),
      );
}

class CasePipeline {
  const CasePipeline({
    required this.caseId,
    this.owner,
    required this.events,
    required this.objects,
    required this.roots,
    required this.anchor,
  });

  final String caseId;
  final String? owner;
  final List<CustodyEvent> events;
  final List<StoredObject> objects;
  final List<RootRecord> roots;
  final AnchorInfo anchor;

  factory CasePipeline.fromJson(Map<String, dynamic> json) {
    final objects = <StoredObject>[];
    for (final raw in _list(json['items'])) {
      final item = _map(raw);
      final subject = 'Item ${_int(item['item_number'])}';
      final size = _int(item['size_bytes']);
      for (final (key, label) in const [
        ('cid_original', 'original'),
        ('cid_copy', 'working copy'),
        ('cid_extracted_text', 'extracted text'),
      ]) {
        final cid = _str(item[key]);
        if (cid != null && cid.isNotEmpty && !objects.any((o) => o.cid == cid)) {
          objects.add(StoredObject(
              label: label, subject: subject, cid: cid, sizeBytes: size));
        }
      }
    }
    for (final raw in _list(json['objects'])) {
      final obj = _map(raw);
      final cid = _str(obj['cid']) ?? '';
      if (objects.any((o) => o.cid == cid)) continue;
      objects.add(StoredObject(
        label: (_str(obj['kind']) ?? '').replaceAll('_', ' '),
        subject: _str(obj['subject']) ?? '',
        cid: cid,
        sizeBytes: _int(obj['size_bytes']),
      ));
    }
    return CasePipeline(
      caseId: _str(json['case_id']) ?? '',
      owner: _str(json['owner']),
      events: [
        for (final e in _list(json['events'])) CustodyEvent.fromJson(_map(e)),
      ],
      objects: objects,
      roots: [for (final r in _list(json['roots'])) RootRecord.fromJson(_map(r))],
      anchor: AnchorInfo.fromJson(_map(json['anchor'])),
    );
  }
}

class VerifyResult {
  const VerifyResult({
    required this.status,
    this.ok,
    this.problems = const [],
    this.pending = const [],
    this.checked = 0,
    this.detail,
  });

  final String status; // checked | disabled | unreachable
  final bool? ok;
  final List<String> problems;
  final List<int> pending;
  final int checked;
  final String? detail;

  factory VerifyResult.fromJson(Map<String, dynamic> json) => VerifyResult(
        status: _str(json['status']) ?? 'checked',
        ok: json['ok'] == null ? null : _bool(json['ok']),
        problems: [for (final p in _list(json['problems'])) '$p'],
        pending: [for (final p in _list(json['pending'])) _int(p)],
        checked: _int(json['checked'] ?? json['events_checked']),
        detail: _str(json['detail']),
      );
}
