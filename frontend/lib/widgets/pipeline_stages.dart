import 'dart:async';

import 'package:flutter/material.dart';

import '../api/models.dart';
import '../l10n/app_copy.dart';
import '../theme/app_theme.dart';
import 'common.dart';

class PipelineStage {
  const PipelineStage(this.id, this.title, this.detail, this.state, {this.mono = false});

  final String id;
  final String title;
  final String detail;
  final StageState state;

  /// Render [detail] in a monospace font (hashes, CIDs).
  final bool mono;
}

StageState _textState(String ocrStatus) => switch (ocrStatus) {
      'completed' => StageState.ok,
      'no_text' || 'empty' => StageState.warn,
      _ => StageState.off,
    };

PipelineStage _textStage(AppCopy t, String ocrStatus, bool image) => PipelineStage(
      'text',
      t(image ? 'stageOcr' : 'stageTextDoc'),
      switch (ocrStatus) {
        'completed' => t('stageTextFound'),
        'no_text' || 'empty' => t('stageNoText'),
        _ => t('stageNotApplicable'),
      },
      _textState(ocrStatus),
    );

PipelineStage _classifyStage(AppCopy t, Classification c) {
  if (c.isOk) {
    final pct = c.confidence == null ? '' : ' · ${(c.confidence! * 100).round()}%';
    return PipelineStage(
      'classify',
      t('stageClassified'),
      '${t('label_${c.label}')}$pct${c.lowConfidence ? ' · ${t('needsReview')}' : ''}',
      c.lowConfidence ? StageState.warn : StageState.ok,
    );
  }
  return PipelineStage(
    'classify',
    t('stageClassified'),
    switch (c.status) {
      'unavailable' => t('stageClassifierOff'),
      'not_applicable' => t('stageNotApplicable'),
      _ => t('stageNothingToClassify'),
    },
    c.status == 'unavailable' ? StageState.warn : StageState.off,
  );
}

PipelineStage _forensicsStage(AppCopy t, Forensics f) {
  if (f.status == 'ok') {
    final parts = [
      t(f.elaAvailable ? 'stageElaDone' : 'stagePhashOnly'),
      if (f.similarCount > 0) t('stageSimilar').replaceAll('{n}', '${f.similarCount}'),
    ];
    return PipelineStage('forensics', t('stageForensics'), parts.join(' · '), StageState.ok);
  }
  return PipelineStage(
    'forensics',
    t('stageForensics'),
    f.status == 'failed' ? t('stageFailed') : t('stageImagesOnly'),
    f.status == 'failed' ? StageState.warn : StageState.off,
  );
}

PipelineStage _severityStage(AppCopy t, String? level, String status, bool provisional) {
  final state = switch (status) {
    'assessed' => provisional ? StageState.warn : StageState.ok,
    'no_indicators' => StageState.ok,
    _ => StageState.warn,
  };
  final text = level != null
      ? '${t('sev_$level')}${provisional ? ' · ${t('provisional')}' : ''}'
      : t('sevStatus_$status');
  return PipelineStage('severity', t('stageSeverity'), text, state);
}

PipelineStage _ledgerStage(AppCopy t, LedgerInfo ledger) => PipelineStage(
      'ledger',
      t('stageLedger'),
      ledger.verified
          ? '${t('stageRoot')} ${shortHash(ledger.root, 12)}'
          : t('stageLedgerProblem'),
      ledger.verified ? StageState.ok : StageState.fail,
      mono: ledger.verified,
    );

PipelineStage _anchorStage(AppCopy t, AnchorInfo anchor) => switch (anchor.status) {
      'anchored' => PipelineStage(
          'anchor',
          t('stageAnchored'),
          '${t('block')} #${anchor.blockNumber ?? '?'} · ${shortHash(anchor.txHash, 10)}',
          StageState.ok,
          mono: true),
      'pending' => PipelineStage(
          'anchor', t('stageAnchored'), t('anchorPending'), StageState.warn),
      _ => PipelineStage('anchor', t('stageAnchored'), t('anchorDisabled'), StageState.off),
    };

const _imageTypes = {'png', 'jpg', 'jpeg', 'webp', 'bmp', 'tif', 'tiff'};

/// The ten stages of one upload, coloured from the real upload response.
List<PipelineStage> stagesFromUpload(AppCopy t, UploadResult r, {bool usesIpfs = true}) {
  final ext = r.filename.split('.').last.toLowerCase();
  return [
    PipelineStage('received', t('stageReceived'),
        '${r.filename} · ${formatBytes(r.sizeBytes)}', StageState.ok),
    PipelineStage('hashed', t('stageHashed'), shortHash(r.sha256, 16), StageState.ok,
        mono: true),
    PipelineStage('encrypted', t('stageEncrypted'), t('stageEncryptedDetail'), StageState.ok),
    PipelineStage('stored', t(usesIpfs ? 'stageStoredIpfs' : 'stageStoredLocal'),
        t('stageStoredDetail'), StageState.ok),
    _textStage(t, r.ocrStatus, _imageTypes.contains(ext)),
    _classifyStage(t, r.classification),
    _forensicsStage(t, r.forensics),
    _severityStage(t, r.severity.level, r.severity.status, r.severity.provisional),
    _ledgerStage(t, r.ledger),
    _anchorStage(t, r.anchor),
  ];
}

/// The same stages rebuilt from a stored item (a case opened later).
List<PipelineStage> stagesFromItem(AppCopy t, EvidenceItem item, CaseOverview overview,
    {bool usesIpfs = true}) {
  final severity = overview.severity;
  return [
    PipelineStage('received', t('stageReceived'),
        '${t('item')} ${item.itemNumber} · ${formatBytes(item.sizeBytes)}', StageState.ok),
    PipelineStage('hashed', t('stageHashed'), shortHash(item.sha256, 16), StageState.ok,
        mono: true),
    PipelineStage('encrypted', t('stageEncrypted'), t('stageEncryptedDetail'), StageState.ok),
    PipelineStage('stored', t(usesIpfs ? 'stageStoredIpfs' : 'stageStoredLocal'),
        t('stageStoredDetail'), StageState.ok),
    _textStage(t, item.ocrStatus, item.type == 'image'),
    _classifyStage(t, item.classification),
    _forensicsStage(t, item.forensics),
    _severityStage(t, severity?.level, severity?.status ?? 'incomplete',
        severity?.provisional ?? false),
    _ledgerStage(t, overview.ledger),
    _anchorStage(t, overview.anchor),
  ];
}

/// A vertical, animated list of stages. Stages light up one after another
/// (about a quarter second apart) whenever [runId] changes.
class PipelineStages extends StatefulWidget {
  const PipelineStages({
    super.key,
    required this.stages,
    required this.runId,
    this.animate = true,
    this.large = false,
    this.onDark = false,
    this.stepDelay = const Duration(milliseconds: 260),
  });

  final List<PipelineStage> stages;
  final String runId;
  final bool animate;
  final bool large;
  final bool onDark;
  final Duration stepDelay;

  @override
  State<PipelineStages> createState() => _PipelineStagesState();
}

class _PipelineStagesState extends State<PipelineStages> {
  Timer? _timer;
  int _shown = 0;

  @override
  void initState() {
    super.initState();
    _start();
  }

  @override
  void didUpdateWidget(PipelineStages old) {
    super.didUpdateWidget(old);
    if (old.runId != widget.runId) {
      _start();
    } else if (_shown >= old.stages.length) {
      _shown = widget.stages.length;
    }
  }

  void _start() {
    _timer?.cancel();
    if (!widget.animate) {
      _shown = widget.stages.length;
      return;
    }
    _shown = 0;
    _timer = Timer.periodic(widget.stepDelay, (timer) {
      if (!mounted) return;
      setState(() => _shown++);
      if (_shown >= widget.stages.length) timer.cancel();
    });
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final stages = widget.stages;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (var i = 0; i < stages.length; i++)
          _StageRow(
            key: ValueKey('stage-${stages[i].id}'),
            stage: stages[i],
            visibleState: i < _shown
                ? stages[i].state
                : (i == _shown ? StageState.running : null),
            last: i == stages.length - 1,
            large: widget.large,
            onDark: widget.onDark,
          ),
      ],
    );
  }
}

class _StageRow extends StatelessWidget {
  const _StageRow({
    super.key,
    required this.stage,
    required this.visibleState,
    required this.last,
    required this.large,
    required this.onDark,
  });

  final PipelineStage stage;
  final StageState? visibleState; // null: not reached yet
  final bool last;
  final bool large;
  final bool onDark;

  @override
  Widget build(BuildContext context) {
    final state = visibleState;
    final dot = large ? 40.0 : 32.0;
    final titleColor = onDark ? const Color(0xFFF5F2DE) : AppTheme.bark;
    final detailColor = onDark ? const Color(0xFFAEB48F) : AppTheme.inkSoft;
    final waiting = state == null;
    return AnimatedOpacity(
      duration: const Duration(milliseconds: 250),
      opacity: waiting ? .35 : 1,
      child: IntrinsicHeight(
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            SizedBox(
              width: dot,
              child: Column(
                children: [
                  AnimatedContainer(
                    duration: const Duration(milliseconds: 250),
                    width: dot,
                    height: dot,
                    decoration: BoxDecoration(
                      shape: BoxShape.circle,
                      color: state == null ? Colors.transparent : state.color,
                      border: Border.all(
                          color: state?.color ?? AppTheme.oliveSoft, width: 2),
                    ),
                    child: AnimatedSwitcher(
                      duration: const Duration(milliseconds: 200),
                      child: state == StageState.running
                          ? Padding(
                              key: const ValueKey('spin'),
                              padding: EdgeInsets.all(large ? 10 : 8),
                              child: const CircularProgressIndicator(
                                  strokeWidth: 2, color: Colors.white),
                            )
                          : Icon(state?.icon ?? Icons.circle_outlined,
                              key: ValueKey(state),
                              size: large ? 22 : 18,
                              color: state == null ? AppTheme.oliveSoft : Colors.white),
                    ),
                  ),
                  if (!last)
                    Expanded(
                      child: AnimatedContainer(
                        duration: const Duration(milliseconds: 250),
                        width: 2,
                        margin: const EdgeInsets.symmetric(vertical: 3),
                        color: state != null && state != StageState.running
                            ? state.color.withValues(alpha: .5)
                            : AppTheme.line,
                      ),
                    ),
                ],
              ),
            ),
            const SizedBox(width: 14),
            Expanded(
              child: Padding(
                padding: EdgeInsets.only(bottom: last ? 0 : (large ? 16 : 12), top: 3),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(stage.title,
                        style: TextStyle(
                            color: titleColor,
                            fontSize: large ? 18 : 14.5,
                            fontWeight: FontWeight.w600)),
                    const SizedBox(height: 2),
                    AnimatedSwitcher(
                      duration: const Duration(milliseconds: 250),
                      child: Text(
                        waiting || state == StageState.running ? '…' : stage.detail,
                        key: ValueKey('${stage.id}-$waiting-${state == StageState.running}'),
                        style: TextStyle(
                          color: detailColor,
                          fontSize: large ? 15 : 12.5,
                          fontFamily: stage.mono ? AppTheme.mono : null,
                          height: 1.4,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
