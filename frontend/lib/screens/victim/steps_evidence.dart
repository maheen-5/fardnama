import 'dart:typed_data';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import '../../api/models.dart';
import '../../l10n/app_copy.dart';
import '../../theme/app_theme.dart';
import '../../widgets/case_companion_widgets.dart';
import '../../widgets/common.dart';
import '../../widgets/layout.dart';
import '../../widgets/pipeline_stages.dart';
import 'case_controller.dart';

typedef GoTo = void Function(int step);

/// Shown by steps that need a case when there is none yet.
class NoCaseYet extends StatelessWidget {
  const NoCaseYet({super.key, required this.t, required this.goTo});

  final AppCopy t;
  final GoTo goTo;

  @override
  Widget build(BuildContext context) {
    return SectionCard(
      child: EmptyState(
        icon: Icons.inventory_2_outlined,
        title: t('noCaseTitle'),
        body: t('noCaseBody'),
        action: FilledButton.icon(
          onPressed: () => goTo(0),
          icon: const Icon(Icons.add),
          label: Text(t('stepTitle0')),
        ),
      ),
    );
  }
}

/// Loading skeleton, friendly error with retry, or [child] once the case
/// overview is available.
Widget overviewGate(CaseController c, AppCopy t, GoTo goTo,
    Widget Function(CaseOverview overview) child) {
  if (c.caseId == null) return NoCaseYet(t: t, goTo: goTo);
  final overview = c.overview;
  if (overview == null) {
    if (c.overviewError != null) {
      return ErrorBanner(
        message: friendlyError(t, c.overviewError!),
        onRetry: c.refreshOverview,
        retryLabel: t('retry'),
      );
    }
    return const SectionCard(child: SkeletonList());
  }
  return child(overview);
}

String typeLabel(AppCopy t, String type) => t('type_$type');

IconData typeIcon(String type) => switch (type) {
      'image' => Icons.image_outlined,
      'pdf' => Icons.picture_as_pdf_outlined,
      'document' => Icons.description_outlined,
      'text' => Icons.notes_outlined,
      _ => Icons.insert_drive_file_outlined,
    };

// ---- Step 1: add evidence ------------------------------------------------------

class AddEvidenceStep extends StatefulWidget {
  const AddEvidenceStep({super.key, required this.c, required this.t, required this.goTo});

  final CaseController c;
  final AppCopy t;
  final GoTo goTo;

  @override
  State<AddEvidenceStep> createState() => _AddEvidenceStepState();
}

class _AddEvidenceStepState extends State<AddEvidenceStep> {
  final List<PendingFile> _files = [];
  final _text = TextEditingController();
  bool _consent = false;
  String? _pickError;

  CaseController get c => widget.c;
  AppCopy get t => widget.t;

  @override
  void initState() {
    super.initState();
    _text.addListener(() => setState(() {}));
  }

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  Future<void> _pick() async {
    setState(() => _pickError = null);
    FilePickerResult? result;
    try {
      result = await FilePicker.platform.pickFiles(
        allowMultiple: true,
        type: FileType.custom,
        allowedExtensions: CaseController.allowedExtensions,
        withData: true,
      );
    } catch (_) {
      setState(() => _pickError = t('pickFailed'));
      return;
    }
    if (!mounted || result == null) return;
    final tooBig = <String>[];
    setState(() {
      for (final file in result!.files) {
        final bytes = file.bytes;
        if (bytes == null) continue;
        if (bytes.length > CaseController.maxUploadBytes) {
          tooBig.add(file.name);
          continue;
        }
        if (_files.any((f) => f.name == file.name && f.bytes.length == bytes.length)) continue;
        _files.add(PendingFile(file.name, bytes));
      }
      if (tooBig.isNotEmpty) _pickError = '${t('fileTooBig')}: ${tooBig.join(', ')}';
    });
  }

  Future<void> _upload() async {
    await c.upload(List.of(_files), _text.text, consent: _consent);
    if (!mounted) return;
    setState(() {
      final failed = c.uploadFailures.map((f) => f.name).toSet();
      _files.removeWhere((f) => !failed.contains(f.name));
      if (!failed.contains('pasted-text.txt')) _text.clear();
      _consent = false;
    });
  }

  @override
  Widget build(BuildContext context) {
    final canUpload = _consent && (_files.isNotEmpty || _text.text.trim().isNotEmpty) &&
        !c.uploading;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        PageHeading(title: t('uploadTitle'), description: t('uploadDesc')),
        _caseBar(),
        const SizedBox(height: 16),
        TwoColumn(
          first: SectionCard(
            title: t('dropTitle'),
            subtitle: t('dropDesc'),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                OutlinedButton.icon(
                  key: const ValueKey('choose-files'),
                  onPressed: c.uploading ? null : _pick,
                  icon: const Icon(Icons.attach_file),
                  label: Text(t('chooseFiles')),
                ),
                const SizedBox(height: 10),
                Text(t('limits'),
                    style: const TextStyle(color: AppTheme.inkSoft, fontSize: 12.5, height: 1.5)),
                if (_pickError != null) ...[
                  const SizedBox(height: 10),
                  ErrorBanner(message: _pickError!),
                ],
                for (final file in _files)
                  ListTile(
                    dense: true,
                    contentPadding: EdgeInsets.zero,
                    leading: Icon(typeIcon(_typeOf(file.name)), color: AppTheme.oliveDeep),
                    title: Text(file.name, overflow: TextOverflow.ellipsis),
                    subtitle: Text(formatBytes(file.bytes.length)),
                    trailing: IconButton(
                      tooltip: t('remove'),
                      icon: const Icon(Icons.close, size: 18),
                      onPressed: c.uploading ? null : () => setState(() => _files.remove(file)),
                    ),
                  ),
              ],
            ),
          ),
          second: SectionCard(
            title: t('pasteTitle'),
            subtitle: t('pasteSub'),
            child: TextField(
              key: const ValueKey('paste-text'),
              controller: _text,
              enabled: !c.uploading,
              minLines: 5,
              maxLines: 9,
              maxLength: CaseController.maxTextChars,
              decoration: InputDecoration(
                hintText: t('pasteHint'),
                filled: true,
                fillColor: AppTheme.paper2,
                border: OutlineInputBorder(borderRadius: BorderRadius.circular(10)),
              ),
            ),
          ),
        ),
        const SizedBox(height: 16),
        SectionCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Material(
                color: Colors.transparent,
                child: CheckboxListTile(
                  key: const ValueKey('upload-consent'),
                  contentPadding: EdgeInsets.zero,
                  controlAffinity: ListTileControlAffinity.leading,
                  activeColor: AppTheme.olive,
                  value: _consent,
                  onChanged: c.uploading ? null : (v) => setState(() => _consent = v ?? false),
                  title: Text(t('uploadConsent'),
                      style: const TextStyle(fontSize: 14, color: AppTheme.bark, height: 1.5)),
                ),
              ),
              const SizedBox(height: 8),
              if (c.uploading) ...[
                Text('${t('uploading')} ${c.uploadingName ?? ''}…',
                    style: const TextStyle(color: AppTheme.oliveDeep, fontSize: 14)),
                const SizedBox(height: 8),
                const LinearProgressIndicator(color: AppTheme.olive, backgroundColor: AppTheme.sage),
              ] else
                Align(
                  alignment: AlignmentDirectional.centerStart,
                  child: FilledButton.icon(
                    key: const ValueKey('upload-button'),
                    onPressed: canUpload ? _upload : null,
                    icon: const Icon(Icons.cloud_upload_outlined),
                    label: Text(t('uploadButton')),
                  ),
                ),
            ],
          ),
        ),
        const SizedBox(height: 16),
        for (final failure in c.uploadFailures)
          ErrorBanner(message: '${failure.name}: ${friendlyError(t, failure.error)}'),
        if (c.lastBatchCount > 0 && !c.uploading)
          InfoBanner(
            icon: Icons.check_circle_outline,
            color: AppTheme.ok,
            background: AppTheme.okSoft,
            message: t('uploadedCount').replaceAll('{n}', '${c.lastBatchCount}'),
          ),
        if (c.lastBatchCount > 0 && !c.uploading)
          Align(
            alignment: AlignmentDirectional.centerStart,
            child: FilledButton.icon(
              key: const ValueKey('see-processing'),
              onPressed: () => widget.goTo(1),
              icon: const Icon(Icons.account_tree_outlined),
              label: Text(t('seeProcessing')),
            ),
          ),
        const SizedBox(height: 16),
        Disclaimer(text: t('controlNote')),
      ],
    );
  }

  Widget _caseBar() {
    final id = c.caseId;
    return SectionCard(
      child: Wrap(
        spacing: 12,
        runSpacing: 10,
        crossAxisAlignment: WrapCrossAlignment.center,
        alignment: WrapAlignment.spaceBetween,
        children: [
          Text(
            id == null ? t('newCaseHint') : t('addingToCase').replaceAll('{id}', shortId(id)),
            style: const TextStyle(color: AppTheme.bark, fontSize: 14.5, height: 1.5),
          ),
          if (id != null)
            OutlinedButton.icon(
              onPressed: c.uploading ? null : c.startNewCase,
              icon: const Icon(Icons.create_new_folder_outlined, size: 18),
              label: Text(t('startNewCase')),
            ),
        ],
      ),
    );
  }

  static String _typeOf(String name) {
    final ext = name.split('.').last.toLowerCase();
    if (CaseController.imageExtensions.contains(ext)) return 'image';
    return {'pdf': 'pdf', 'docx': 'document', 'txt': 'text'}[ext] ?? 'file';
  }
}

// ---- Step 2: read & organize (the pipeline) --------------------------------------

class ProcessingStep extends StatelessWidget {
  const ProcessingStep({super.key, required this.c, required this.t, required this.goTo});

  final CaseController c;
  final AppCopy t;
  final GoTo goTo;

  @override
  Widget build(BuildContext context) {
    final heading = PageHeading(title: t('processingTitle'), description: t('processingDesc'));
    if (c.caseId == null) return Column(children: [heading, NoCaseYet(t: t, goTo: goTo)]);
    final session = c.uploads.where((u) => u.result.caseId == c.caseId).toList().reversed;
    final cards = <Widget>[
      for (final entry in session)
        _PipelineCard(
          title: entry.name,
          subtitle: formatDate(entry.at),
          stages: stagesFromUpload(t, entry.result, usesIpfs: c.usesIpfs),
          runId: entry.result.evidenceId,
        ),
    ];
    final shownIds = session.map((u) => u.result.evidenceId).toSet();
    final overview = c.overview;
    if (overview != null) {
      for (final item in overview.items.reversed) {
        if (shownIds.contains(item.evidenceId)) continue;
        cards.add(_PipelineCard(
          title: '${t('item')} ${item.itemNumber} · ${typeLabel(t, item.type)}',
          subtitle: formatDate(item.createdAt),
          stages: stagesFromItem(t, item, overview, usesIpfs: c.usesIpfs),
          runId: item.evidenceId,
          animate: false,
        ));
      }
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        heading,
        InfoBanner(message: t('pipelineLegend')),
        if (cards.isEmpty && c.overviewLoading) const SectionCard(child: SkeletonList()),
        if (cards.isEmpty && c.overviewError != null)
          ErrorBanner(message: friendlyError(t, c.overviewError!),
              onRetry: c.refreshOverview, retryLabel: t('retry')),
        for (final card in cards) ...[card, const SizedBox(height: 16)],
        if (overview != null && overview.anchor.status == 'disabled')
          Disclaimer(text: t('anchoringDisabledNote')),
      ],
    );
  }
}

class _PipelineCard extends StatelessWidget {
  const _PipelineCard({required this.title, required this.subtitle, required this.stages,
      required this.runId, this.animate = true});

  final String title;
  final String subtitle;
  final List<PipelineStage> stages;
  final String runId;
  final bool animate;

  @override
  Widget build(BuildContext context) {
    return SectionCard(
      key: ValueKey('pipeline-$runId'),
      title: title,
      subtitle: subtitle,
      child: PipelineStages(stages: stages, runId: runId, animate: animate),
    );
  }
}

// ---- Step 5: timeline ------------------------------------------------------------

class TimelineStep extends StatefulWidget {
  const TimelineStep({super.key, required this.c, required this.t, required this.goTo});

  final CaseController c;
  final AppCopy t;
  final GoTo goTo;

  @override
  State<TimelineStep> createState() => _TimelineStepState();
}

class _TimelineStepState extends State<TimelineStep> {
  @override
  void initState() {
    super.initState();
    final c = widget.c;
    if (c.caseId != null && c.timeline == null && !c.timelineLoading) {
      WidgetsBinding.instance.addPostFrameCallback((_) => c.loadTimeline());
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.c;
    final t = widget.t;
    final heading = PageHeading(
      title: t('timelineTitle'),
      description: t('timelineDesc'),
      trailing: c.caseId == null
          ? null
          : OutlinedButton.icon(
              onPressed: c.timelineLoading ? null : c.loadTimeline,
              icon: const Icon(Icons.refresh, size: 18),
              label: Text(t('refresh')),
            ),
    );
    if (c.caseId == null) {
      return Column(children: [heading, NoCaseYet(t: t, goTo: widget.goTo)]);
    }
    final entries = c.timeline;
    Widget body;
    if (c.timelineError != null) {
      body = ErrorBanner(message: friendlyError(t, c.timelineError!),
          onRetry: c.loadTimeline, retryLabel: t('retry'));
    } else if (entries == null) {
      body = const SectionCard(child: SkeletonList(rows: 4));
    } else if (entries.isEmpty) {
      body = SectionCard(child: EmptyState(icon: Icons.timeline, title: t('timelineEmpty')));
    } else {
      body = SectionCard(
        child: Column(
          children: [
            for (var i = 0; i < entries.length; i++)
              TimelineEvent(
                date: formatDate(entries[i].timestamp, seconds: true),
                title: t('timeline_${entries[i].stage}') == 'timeline_${entries[i].stage}'
                    ? entries[i].description
                    : t('timeline_${entries[i].stage}'),
                detail: '${entries[i].caseLevel ? t('wholeCase') : '${t('item')} '
                    '${entries[i].itemNumber}'} · ${t('fingerprint')} '
                    '${shortHash(entries[i].outputHash, 12)}',
                isCritical: entries[i].stage == 'REPORT',
                isLast: i == entries.length - 1,
              ),
          ],
        ),
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [heading, body, const SizedBox(height: 14), Disclaimer(text: t('timelineNote'))],
    );
  }
}

// ---- Step 6: evidence vault --------------------------------------------------------

class VaultStep extends StatelessWidget {
  const VaultStep({super.key, required this.c, required this.t, required this.goTo});

  final CaseController c;
  final AppCopy t;
  final GoTo goTo;

  Future<void> _verify(BuildContext context) async {
    FilePickerResult? result;
    try {
      result = await FilePicker.platform.pickFiles(withData: true);
    } catch (_) {
      return;
    }
    final file = result?.files.single;
    if (file?.bytes == null) return;
    c.verifyFile(file!.name, file.bytes!);
  }

  Future<void> _showEla(BuildContext context, EvidenceItem item) async {
    try {
      final png = await c.elaPanel(item);
      if (!context.mounted) return;
      await showDialog<void>(
        context: context,
        builder: (context) => Dialog(
          insetPadding: const EdgeInsets.all(24),
          child: Padding(
            padding: const EdgeInsets.all(20),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('${t('elaTitle')} · ${t('item')} ${item.itemNumber}',
                    style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w600)),
                const SizedBox(height: 6),
                Text(t('elaPanelHelp'),
                    style: const TextStyle(color: AppTheme.inkSoft, fontSize: 13.5)),
                const SizedBox(height: 12),
                Flexible(
                    child: InteractiveViewer(child: Image.memory(Uint8List.fromList(png)))),
                const SizedBox(height: 10),
                Text(t('elaCaution'),
                    style: const TextStyle(color: AppTheme.inkSoft, fontSize: 12.5)),
                Align(
                  alignment: AlignmentDirectional.centerEnd,
                  child: TextButton(
                      onPressed: () => Navigator.of(context).pop(), child: Text(t('close'))),
                ),
              ],
            ),
          ),
        ),
      );
    } catch (error) {
      if (!context.mounted) return;
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(friendlyError(t, error))));
    }
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        PageHeading(title: t('vaultTitle'), description: t('vaultDesc')),
        overviewGate(c, t, goTo, (overview) {
          final verified = overview.ledger.verified;
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              SectionCard(
                child: Column(
                  children: [
                    for (final item in overview.items)
                      _VaultItem(
                        item: item,
                        name: c.nameFor(item.evidenceId),
                        verified: verified,
                        t: t,
                        onEla: item.forensics.elaAvailable ? () => _showEla(context, item) : null,
                      ),
                  ],
                ),
              ),
              const SizedBox(height: 16),
              SectionCard(
                title: t('verifyTitle'),
                subtitle: t('verifySub'),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    OutlinedButton.icon(
                      key: const ValueKey('verify-file'),
                      onPressed: () => _verify(context),
                      icon: const Icon(Icons.fact_check_outlined),
                      label: Text(t('verifyButton')),
                    ),
                    if (c.verifyResult != null) ...[
                      const SizedBox(height: 14),
                      _VerifyOutcome(result: c.verifyResult!, t: t),
                    ],
                  ],
                ),
              ),
              const SizedBox(height: 12),
              Text(t('vaultDisclosure'),
                  style: const TextStyle(color: AppTheme.inkSoft, fontSize: 12.5, height: 1.5)),
            ],
          );
        }),
      ],
    );
  }
}

class _VaultItem extends StatelessWidget {
  const _VaultItem({required this.item, required this.name, required this.verified,
      required this.t, this.onEla});

  final EvidenceItem item;
  final String? name;
  final bool verified;
  final AppCopy t;
  final VoidCallback? onEla;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(vertical: 14),
      decoration: const BoxDecoration(border: Border(bottom: BorderSide(color: AppTheme.line))),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Container(
            width: 50,
            height: 50,
            decoration: BoxDecoration(
                color: AppTheme.sage, borderRadius: BorderRadius.circular(9)),
            child: Icon(typeIcon(item.type), color: AppTheme.oliveDeep),
          ),
          const SizedBox(width: 14),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Wrap(
                  spacing: 10,
                  runSpacing: 6,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Text('${t('item')} ${item.itemNumber}${name != null ? ' · $name' : ''}',
                        style: const TextStyle(
                            color: AppTheme.bark, fontSize: 15, fontWeight: FontWeight.w600)),
                    StatusPill(
                      label: t(verified ? 'integrityVerified' : 'integrityProblem'),
                      state: verified ? StageState.ok : StageState.fail,
                      icon: verified ? Icons.verified_outlined : Icons.gpp_bad_outlined,
                    ),
                  ],
                ),
                const SizedBox(height: 3),
                Text('${typeLabel(t, item.type)} · ${item.extension.toUpperCase()} · '
                    '${formatBytes(item.sizeBytes)} · ${t('added')} ${formatDate(item.createdAt)}',
                    style: const TextStyle(color: AppTheme.inkSoft, fontSize: 13)),
                const SizedBox(height: 6),
                const Text('SHA-256', style: TextStyle(
                    color: AppTheme.inkSoft, fontSize: 11.5, fontWeight: FontWeight.w700)),
                HashText(value: item.sha256, full: true, size: 12.5, copiedLabel: t('copied')),
                if (onEla != null)
                  TextButton.icon(
                    onPressed: onEla,
                    icon: const Icon(Icons.image_search_outlined, size: 18),
                    label: Text(t('viewEla')),
                  ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _VerifyOutcome extends StatelessWidget {
  const _VerifyOutcome({required this.result, required this.t});

  final VerifyMatch result;
  final AppCopy t;

  @override
  Widget build(BuildContext context) {
    final match = result.item;
    return Column(
      key: const ValueKey('verify-outcome'),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        PassFailBadge(
          label: t(match != null ? 'verifyMatch' : 'verifyNoMatch'),
          state: match != null ? StageState.ok : StageState.fail,
          detail: match != null
              ? t('verifyMatchDetail').replaceAll('{n}', '${match.itemNumber}')
              : t('verifyNoMatchDetail'),
        ),
        const SizedBox(height: 10),
        Text('${result.filename} · SHA-256',
            style: const TextStyle(color: AppTheme.inkSoft, fontSize: 12.5)),
        HashText(value: result.sha256, full: true, copiedLabel: t('copied')),
      ],
    );
  }
}
