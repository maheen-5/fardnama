import 'package:flutter/material.dart';

import '../../api/models.dart';
import '../../api/platform/download.dart';
import '../../l10n/app_copy.dart';
import '../../theme/app_theme.dart';
import '../../widgets/case_companion_widgets.dart';
import '../../widgets/common.dart';
import '../../widgets/layout.dart';
import 'case_controller.dart';
import 'steps_evidence.dart';

Color severityColor(String? level) => switch (level) {
      'Critical' => AppTheme.fail,
      'High' => const Color(0xFFB5562F),
      'Medium' => AppTheme.warn,
      'Low' => AppTheme.ok,
      _ => AppTheme.off,
    };

// ---- Step 3: understand -------------------------------------------------------------

class UnderstandStep extends StatelessWidget {
  const UnderstandStep({super.key, required this.c, required this.t, required this.goTo});

  final CaseController c;
  final AppCopy t;
  final GoTo goTo;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        PageHeading(title: t('understandTitle'), description: t('understandDesc')),
        overviewGate(c, t, goTo, (overview) => Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                SectionCard(
                  title: t('perItemTitle'),
                  subtitle: t('perItemSub'),
                  child: Column(children: [
                    for (final item in overview.items)
                      _ClassificationRow(item: item, name: c.nameFor(item.evidenceId), t: t),
                  ]),
                ),
                const SizedBox(height: 16),
                _SummaryCard(c: c, t: t),
              ],
            )),
      ],
    );
  }
}

class _ClassificationRow extends StatelessWidget {
  const _ClassificationRow({required this.item, required this.name, required this.t});

  final EvidenceItem item;
  final String? name;
  final AppCopy t;

  @override
  Widget build(BuildContext context) {
    final cls = item.classification;
    final pills = <Widget>[];
    if (cls.isOk) {
      final abusive = cls.label != 'Neutral';
      pills.add(StatusPill(
        label: t('label_${cls.label}'),
        state: abusive ? StageState.warn : StageState.ok,
        icon: abusive ? Icons.report_outlined : Icons.check_circle_outline,
      ));
      if (cls.confidence != null) {
        pills.add(StatusPill(
          label: '${t('confidence')} ${(cls.confidence! * 100).round()}%',
          state: StageState.off,
        ));
      }
      if (cls.lowConfidence) {
        pills.add(StatusPill(
            label: t('needsReview'), state: StageState.warn, icon: Icons.flag_outlined));
      }
    } else {
      pills.add(StatusPill(label: t('cls_${cls.status}'), state: StageState.off));
    }
    if (cls.doxxing) {
      pills.add(StatusPill(
        label: '${t('doxxingFlag')}${cls.doxxingTypes.isEmpty ? '' : ': ${cls.doxxingTypes.join(', ')}'}',
        state: StageState.fail,
        icon: Icons.badge_outlined,
      ));
    }
    return Container(
      padding: const EdgeInsets.symmetric(vertical: 12),
      decoration: const BoxDecoration(border: Border(bottom: BorderSide(color: AppTheme.line))),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(typeIcon(item.type), color: AppTheme.oliveDeep),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('${t('item')} ${item.itemNumber}${name != null ? ' · $name' : ''}',
                    style: const TextStyle(
                        color: AppTheme.bark, fontSize: 15, fontWeight: FontWeight.w600)),
                const SizedBox(height: 7),
                Wrap(spacing: 8, runSpacing: 6, children: pills),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _SummaryCard extends StatelessWidget {
  const _SummaryCard({required this.c, required this.t});

  final CaseController c;
  final AppCopy t;

  @override
  Widget build(BuildContext context) {
    final job = c.summary;
    final Widget body;
    if (job.status == 'ready' && job.summary != null) {
      body = Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SelectableText(job.summary!,
              key: const ValueKey('summary-text'),
              style: const TextStyle(color: AppTheme.bark, fontSize: 15, height: 1.65)),
          if (job.missingInfo.isNotEmpty) ...[
            const SizedBox(height: 12),
            Text(t('missingInfo'),
                style: const TextStyle(fontWeight: FontWeight.w600, color: AppTheme.bark)),
            for (final m in job.missingInfo) Text('• $m',
                style: const TextStyle(color: AppTheme.inkSoft, height: 1.6)),
          ],
          const SizedBox(height: 12),
          Disclaimer(text: job.disclaimer ?? t('summaryDisclaimer')),
        ],
      );
    } else if (job.isPending) {
      body = Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(t('summaryPending'), style: const TextStyle(color: AppTheme.oliveDeep)),
          const SizedBox(height: 10),
          const LinearProgressIndicator(color: AppTheme.olive, backgroundColor: AppTheme.sage),
        ],
      );
    } else {
      body = Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (job.status == 'failed')
            InfoBanner(message: t('summaryFailed'), icon: Icons.cloud_off_outlined),
          if (c.summaryError != null)
            InfoBanner(message: friendlyError(t, c.summaryError!), icon: Icons.cloud_off_outlined),
          Text(t('summaryIntro'),
              style: const TextStyle(color: AppTheme.inkSoft, fontSize: 14, height: 1.6)),
          const SizedBox(height: 12),
          FilledButton.icon(
            key: const ValueKey('request-summary'),
            onPressed: c.summaryLoading ? null : c.requestSummary,
            icon: const Icon(Icons.auto_awesome_outlined),
            label: Text(t(job.status == 'failed' ? 'summaryRetry' : 'summaryButton')),
          ),
        ],
      );
    }
    return SectionCard(title: t('summaryTitle'), subtitle: t('summarySub'), child: body);
  }
}

// ---- Step 4: assessment -------------------------------------------------------------

class AssessmentStep extends StatelessWidget {
  const AssessmentStep({super.key, required this.c, required this.t, required this.goTo});

  final CaseController c;
  final AppCopy t;
  final GoTo goTo;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        PageHeading(title: t('assessTitle'), description: t('assessDesc')),
        overviewGate(c, t, goTo, (overview) {
          final sev = overview.severity;
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              SectionCard(
                title: t('severityTitle'),
                subtitle: t('severitySub'),
                child: sev == null || sev.level == null
                    ? EmptyState(
                        icon: Icons.hourglass_empty,
                        title: t('sevStatus_${sev?.status ?? 'incomplete'}'),
                        body: sev?.possibleLevel == null
                            ? t('severityNone')
                            : t('possibleLevel').replaceAll('{level}',
                                t('sev_${sev!.possibleLevel}')),
                      )
                    : _SeverityBody(sev: sev, t: t),
              ),
              const SizedBox(height: 16),
              _PecaCard(t: t),
            ],
          );
        }),
      ],
    );
  }
}

class _SeverityBody extends StatelessWidget {
  const _SeverityBody({required this.sev, required this.t});

  final SeverityDetail sev;
  final AppCopy t;

  @override
  Widget build(BuildContext context) {
    final color = severityColor(sev.level);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Wrap(
          spacing: 12,
          runSpacing: 8,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            Container(
              key: const ValueKey('severity-badge'),
              padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 10),
              decoration: BoxDecoration(
                color: color.withValues(alpha: .12),
                borderRadius: BorderRadius.circular(12),
                border: Border.all(color: color, width: 1.5),
              ),
              child: Text(t('sev_${sev.level}'),
                  style: TextStyle(color: color, fontSize: 22, fontWeight: FontWeight.w700)),
            ),
            if (sev.provisional)
              StatusPill(label: t('provisional'), state: StageState.warn),
            if (sev.reviewCount > 0)
              StatusPill(
                label: t('reviewCount').replaceAll('{n}', '${sev.reviewCount}'),
                state: StageState.warn,
                icon: Icons.flag_outlined,
              ),
          ],
        ),
        if (sev.rationale.isNotEmpty) ...[
          const SizedBox(height: 16),
          Text(t('why'), style: const TextStyle(fontWeight: FontWeight.w600, color: AppTheme.bark)),
          const SizedBox(height: 4),
          for (final r in sev.rationale)
            Padding(
              padding: const EdgeInsets.only(bottom: 4),
              child: Text('• $r', style: const TextStyle(color: AppTheme.bark, height: 1.55)),
            ),
        ],
        if (sev.limits.isNotEmpty) ...[
          const SizedBox(height: 12),
          Text(t('limitsTitle'),
              style: const TextStyle(fontWeight: FontWeight.w600, color: AppTheme.bark)),
          const SizedBox(height: 4),
          for (final l in sev.limits)
            Text('• $l', style: const TextStyle(color: AppTheme.inkSoft, height: 1.55)),
        ],
        const SizedBox(height: 14),
        Disclaimer(text: sev.disclaimer ?? t('severityDisclaimer')),
      ],
    );
  }
}

class _PecaCard extends StatelessWidget {
  const _PecaCard({required this.t});

  final AppCopy t;

  @override
  Widget build(BuildContext context) {
    const sections = ['11', '16', '20', '21', '24'];
    return SectionCard(
      key: const ValueKey('peca-card'),
      title: t('pecaTitle'),
      subtitle: t('pecaSub'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          InfoBanner(message: t('pecaNotAi'), icon: Icons.menu_book_outlined),
          for (final s in sections)
            FieldRow(label: '${t('section')} $s', value: t('peca_$s'), last: s == sections.last),
        ],
      ),
    );
  }
}

// ---- Step 7: report --------------------------------------------------------------------

class ReportStep extends StatefulWidget {
  const ReportStep({super.key, required this.c, required this.t, required this.goTo});

  final CaseController c;
  final AppCopy t;
  final GoTo goTo;

  @override
  State<ReportStep> createState() => _ReportStepState();
}

class _ReportStepState extends State<ReportStep> {
  bool _consent = false;
  bool _includeText = false;
  bool _downloading = false;
  String? _downloadError;

  CaseController get c => widget.c;
  AppCopy get t => widget.t;

  Future<void> _download() async {
    setState(() {
      _downloading = true;
      _downloadError = null;
    });
    try {
      final bytes = await c.downloadReport();
      await saveBytes(bytes, 'fardnama-report-${shortId(c.caseId!)}.pdf', 'application/pdf');
    } catch (error) {
      if (mounted) setState(() => _downloadError = friendlyError(t, error));
    } finally {
      if (mounted) setState(() => _downloading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final report = c.report;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        PageHeading(title: t('reportTitle'), description: t('reportDesc')),
        overviewGate(c, t, widget.goTo, (overview) => Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                SectionCard(
                  title: t('reportOptions'),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Material(
                        color: Colors.transparent,
                        child: SwitchListTile(
                          key: const ValueKey('include-text'),
                          contentPadding: EdgeInsets.zero,
                          activeThumbColor: AppTheme.olive,
                          value: _includeText,
                          onChanged: c.reportBusy ? null : (v) => setState(() => _includeText = v),
                          title: Text(t('includeText')),
                          subtitle: Text(t('includeTextSub'),
                              style: const TextStyle(color: AppTheme.inkSoft, fontSize: 13)),
                        ),
                      ),
                      Material(
                        color: Colors.transparent,
                        child: CheckboxListTile(
                          key: const ValueKey('report-consent'),
                          contentPadding: EdgeInsets.zero,
                          controlAffinity: ListTileControlAffinity.leading,
                          activeColor: AppTheme.olive,
                          value: _consent,
                          onChanged: c.reportBusy
                              ? null
                              : (v) => setState(() => _consent = v ?? false),
                          title: Text(t('reportConsent'),
                              style: const TextStyle(fontSize: 14, height: 1.5)),
                        ),
                      ),
                      const SizedBox(height: 10),
                      Align(
                        alignment: AlignmentDirectional.centerStart,
                        child: FilledButton.icon(
                          key: const ValueKey('generate-report'),
                          onPressed: _consent && !c.reportBusy && overview.items.isNotEmpty
                              ? () => c.generateReport(includeText: _includeText)
                              : null,
                          icon: c.reportBusy
                              ? const SizedBox(width: 16, height: 16,
                                  child: CircularProgressIndicator(
                                      strokeWidth: 2, color: Colors.white))
                              : const Icon(Icons.picture_as_pdf_outlined),
                          label: Text(t(c.reportBusy ? 'generating' : 'generateReport')),
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 16),
                if (c.reportError != null) ErrorBanner(message: friendlyError(t, c.reportError!)),
                if (report != null)
                  SectionCard(
                    key: const ValueKey('report-ready'),
                    title: t('reportReady'),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        FieldRow(label: t('generatedAt'), value: formatDate(report.generatedAt)),
                        FieldRow(label: t('size'), value: formatBytes(report.sizeBytes)),
                        FieldRow(
                            label: t('severityTitle'),
                            value: report.severityLevel == null
                                ? '—'
                                : t('sev_${report.severityLevel}')),
                        FieldRow(
                            label: t('includeText'),
                            value: t(report.textIncluded ? 'yes' : 'no'),
                            last: true),
                        const SizedBox(height: 10),
                        const Text('SHA-256',
                            style: TextStyle(
                                color: AppTheme.inkSoft,
                                fontSize: 11.5,
                                fontWeight: FontWeight.w700)),
                        HashText(value: report.sha256, full: true, copiedLabel: t('copied')),
                        const SizedBox(height: 14),
                        if (_downloadError != null) ErrorBanner(message: _downloadError!),
                        Align(
                          alignment: AlignmentDirectional.centerStart,
                          child: FilledButton.icon(
                            key: const ValueKey('download-report'),
                            onPressed: _downloading ? null : _download,
                            icon: const Icon(Icons.download_outlined),
                            label: Text(t('downloadReport')),
                          ),
                        ),
                        const SizedBox(height: 12),
                        Disclaimer(text: report.disclaimer ?? t('reportDisclaimer')),
                      ],
                    ),
                  ),
              ],
            )),
      ],
    );
  }
}
