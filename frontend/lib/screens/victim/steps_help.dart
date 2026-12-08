import 'package:flutter/material.dart';

import '../../app_scope.dart';
import '../../l10n/app_copy.dart';
import '../../theme/app_theme.dart';
import '../../widgets/case_companion_widgets.dart';
import '../../widgets/common.dart';
import '../../widgets/layout.dart';
import 'case_controller.dart';
import 'steps_findings.dart';

// ---- Step 8: support (static guidance, no chatbot) --------------------------------------

class SupportStep extends StatelessWidget {
  const SupportStep({super.key, required this.t});

  final AppCopy t;

  @override
  Widget build(BuildContext context) {
    const contacts = [
      ('nccia', '☎'),
      ('police15', '🚓'),
      ('rescue1122', '🚑'),
      ('drf', '💬'),
      ('mohr', '⚖'),
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        PageHeading(title: t('supportTitle'), description: t('supportDesc')),
        InfoBanner(message: t('notLegalAdvice'), icon: Icons.gavel_outlined),
        TwoColumn(
          first: SectionCard(
            title: t('whoToContact'),
            child: Column(children: [
              for (final (key, icon) in contacts)
                NoticeItem(iconText: icon, title: t('contact_${key}_title'),
                    body: t('contact_${key}_body')),
            ]),
          ),
          second: SectionCard(
            title: t('howToReport'),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                for (var i = 1; i <= 5; i++) Recommendation(text: t('reportStep$i')),
              ],
            ),
          ),
        ),
        const SizedBox(height: 16),
        Disclaimer(text: t('supportVerify')),
      ],
    );
  }
}

// ---- Step 9: safety and account ----------------------------------------------------------

class SafetyStep extends StatelessWidget {
  const SafetyStep({super.key, required this.c, required this.t, required this.onSos});

  final CaseController c;
  final AppCopy t;
  final VoidCallback onSos;

  Future<void> _delete(BuildContext context) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(t('deleteConfirmTitle')),
        content: Text(t('deleteConfirmBody')),
        actions: [
          TextButton(
              onPressed: () => Navigator.of(context).pop(false), child: Text(t('cancel'))),
          FilledButton(
            key: const ValueKey('confirm-delete'),
            style: FilledButton.styleFrom(backgroundColor: AppTheme.fail),
            onPressed: () => Navigator.of(context).pop(true),
            child: Text(t('deleteForever')),
          ),
        ],
      ),
    );
    if (confirmed != true) return;
    try {
      await c.deleteCurrentCase();
      if (context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t('deleted'))));
      }
    } catch (error) {
      if (context.mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(friendlyError(t, error))));
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final session = AppScope.of(context).session;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        PageHeading(title: t('safetyTitle'), description: t('safetyDesc')),
        TwoColumn(
          first: SectionCard(
            title: t('sosTitle'),
            subtitle: t('sosSub'),
            child: Align(
              alignment: AlignmentDirectional.centerStart,
              child: FilledButton.icon(
                style: FilledButton.styleFrom(backgroundColor: AppTheme.fail),
                onPressed: onSos,
                icon: const Icon(Icons.sos_outlined),
                label: Text(t('sosTry')),
              ),
            ),
          ),
          second: SectionCard(
            title: t('accountTitle'),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                FieldRow(label: t('email'), value: session.user?.email ?? ''),
                const SizedBox(height: 10),
                Row(children: [
                  Text(t('language'), style: const TextStyle(color: AppTheme.inkSoft)),
                  const Spacer(),
                  const LanguageSwitch(),
                ]),
                const SizedBox(height: 14),
                Align(
                  alignment: AlignmentDirectional.centerStart,
                  child: OutlinedButton.icon(
                    onPressed: session.logout,
                    icon: const Icon(Icons.logout, size: 18),
                    label: Text(t('logout')),
                  ),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 16),
        SectionCard(
          title: t('myCases'),
          subtitle: t('myCasesSub'),
          child: _casesList(context),
        ),
        const SizedBox(height: 16),
        if (c.caseId != null)
          SectionCard(
            title: t('deleteTitle'),
            subtitle: t('deleteCaseSub'),
            child: Align(
              alignment: AlignmentDirectional.centerStart,
              child: OutlinedButton.icon(
                key: const ValueKey('delete-case'),
                style: OutlinedButton.styleFrom(foregroundColor: AppTheme.fail),
                onPressed: () => _delete(context),
                icon: const Icon(Icons.delete_forever_outlined),
                label: Text(t('deleteCase').replaceAll('{id}', shortId(c.caseId!))),
              ),
            ),
          ),
      ],
    );
  }

  Widget _casesList(BuildContext context) {
    if (c.casesError != null) {
      return ErrorBanner(
          message: friendlyError(t, c.casesError!), onRetry: c.loadCases, retryLabel: t('retry'));
    }
    if (c.casesLoading && c.cases.isEmpty) return const SkeletonList(rows: 2);
    if (c.cases.isEmpty) {
      return EmptyState(icon: Icons.folder_open_outlined, title: t('noCasesYet'));
    }
    return Column(children: [
      for (final s in c.cases)
        ListTile(
          contentPadding: EdgeInsets.zero,
          selected: s.caseId == c.caseId,
          selectedColor: AppTheme.oliveDeep,
          leading: Icon(s.caseId == c.caseId ? Icons.folder : Icons.folder_outlined),
          title: Text('${t('case')} ${shortId(s.caseId)}'),
          subtitle: Text('${formatDate(s.createdAt)} · '
              '${t('itemsCount').replaceAll('{n}', '${s.itemCount}')}'),
          trailing: s.severityLevel == null
              ? null
              : Text(t('sev_${s.severityLevel}'),
                  style: TextStyle(
                      color: severityColor(s.severityLevel), fontWeight: FontWeight.w600)),
          onTap: s.caseId == c.caseId ? null : () => c.openCase(s.caseId),
        ),
    ]);
  }
}
