import 'package:flutter/material.dart';

import '../../app_scope.dart';
import '../../l10n/app_copy.dart';
import '../../theme/app_theme.dart';
import '../../widgets/case_companion_widgets.dart';
import '../../widgets/common.dart';
import '../../widgets/layout.dart';
import 'case_controller.dart';
import 'steps_evidence.dart';
import 'steps_findings.dart';
import 'steps_help.dart';

/// The victim app: nine steps in the original sidebar layout, all on real data.
class VictimShell extends StatefulWidget {
  const VictimShell({super.key, this.controller});

  /// Injected by tests; otherwise created from the app's API client.
  final CaseController? controller;

  @override
  State<VictimShell> createState() => _VictimShellState();
}

class _VictimShellState extends State<VictimShell> {
  static const stepCount = 9;
  CaseController? _controller;
  int _step = 0;

  CaseController get c => _controller!;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_controller == null) {
      _controller = widget.controller ?? CaseController(AppScope.of(context).api);
      _controller!.init();
    }
  }

  @override
  void dispose() {
    if (widget.controller == null) _controller?.dispose();
    super.dispose();
  }

  void _goTo(int step) => setState(() => _step = step.clamp(0, stepCount - 1));

  void _sos(AppCopy t) =>
      showDialog<void>(context: context, builder: (_) => SosDialog(copy: t));

  Widget _stepBody(AppCopy t) {
    return switch (_step) {
      0 => AddEvidenceStep(c: c, t: t, goTo: _goTo),
      1 => ProcessingStep(c: c, t: t, goTo: _goTo),
      2 => UnderstandStep(c: c, t: t, goTo: _goTo),
      3 => AssessmentStep(c: c, t: t, goTo: _goTo),
      4 => TimelineStep(c: c, t: t, goTo: _goTo),
      5 => VaultStep(c: c, t: t, goTo: _goTo),
      6 => ReportStep(c: c, t: t, goTo: _goTo),
      7 => SupportStep(t: t),
      _ => SafetyStep(c: c, t: t, onSos: () => _sos(t)),
    };
  }

  @override
  Widget build(BuildContext context) {
    final scope = AppScope.of(context);
    return ListenableBuilder(
      listenable: Listenable.merge([scope.language, c]),
      builder: (context, _) {
        final t = scope.language.copy;
        return Directionality(
          textDirection: scope.language.isUrdu ? TextDirection.rtl : TextDirection.ltr,
          child: Scaffold(
            body: SafeArea(
              child: LayoutBuilder(builder: (context, constraints) {
                final compact = constraints.maxWidth < 860;
                return Row(
                  children: [
                    if (!compact) _Sidebar(step: _step, t: t, c: c, goTo: _goTo),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          if (compact) _MobileNav(step: _step, t: t, goTo: _goTo),
                          Expanded(
                            child: Stack(
                              children: [
                                SingleChildScrollView(
                                  key: ValueKey('step-$_step'),
                                  padding: EdgeInsetsDirectional.fromSTEB(
                                      compact ? 16 : 48, compact ? 22 : 36,
                                      compact ? 16 : 48, 100),
                                  child: Align(
                                    alignment: AlignmentDirectional.topStart,
                                    child: ConstrainedBox(
                                      constraints: const BoxConstraints(maxWidth: 1000),
                                      child: Column(
                                        crossAxisAlignment: CrossAxisAlignment.stretch,
                                        children: [
                                          _StepHeader(step: _step, t: t, c: c),
                                          AnimatedSwitcher(
                                            duration: const Duration(milliseconds: 220),
                                            child: KeyedSubtree(
                                              key: ValueKey('body-$_step-${c.caseId}'),
                                              child: _stepBody(t),
                                            ),
                                          ),
                                          const SizedBox(height: 28),
                                          const Divider(color: AppTheme.line),
                                          const SizedBox(height: 16),
                                          _StepNavigation(step: _step, t: t, goTo: _goTo),
                                        ],
                                      ),
                                    ),
                                  ),
                                ),
                                PositionedDirectional(
                                  end: compact ? 14 : 26,
                                  bottom: compact ? 14 : 26,
                                  child: _SosButton(t: t, compact: compact, onSos: () => _sos(t)),
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ),
                  ],
                );
              }),
            ),
          ),
        );
      },
    );
  }
}

class _StepHeader extends StatelessWidget {
  const _StepHeader({required this.step, required this.t, required this.c});

  final int step;
  final AppCopy t;
  final CaseController c;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 14),
      child: Wrap(
        spacing: 12,
        runSpacing: 8,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          Text(t('stepOf').replaceAll('{n}', '${step + 1}'),
              style: const TextStyle(
                  color: AppTheme.inkSoft, fontSize: 13, fontWeight: FontWeight.w600)),
          if (c.caseId != null)
            StatusPill(
              label: '${t('case')} ${shortId(c.caseId!)}',
              state: StageState.ok,
              icon: Icons.folder_open_outlined,
            ),
        ],
      ),
    );
  }
}

class _Sidebar extends StatelessWidget {
  const _Sidebar({required this.step, required this.t, required this.c, required this.goTo});

  final int step;
  final AppCopy t;
  final CaseController c;
  final void Function(int) goTo;

  @override
  Widget build(BuildContext context) {
    final session = AppScope.of(context).session;
    return Container(
      width: 290,
      height: double.infinity,
      padding: const EdgeInsets.fromLTRB(22, 24, 22, 18),
      decoration: const BoxDecoration(
        gradient: LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: [Color(0xFF3A4028), Color(0xFF262B19)],
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Flexible(child: Brand(onDark: true)),
              LanguageSwitch(onDark: true),
            ],
          ),
          Padding(
            padding: const EdgeInsetsDirectional.fromSTEB(46, 8, 0, 18),
            child: Text(t('brandTagline'),
                style: const TextStyle(color: Color(0xFFAEB48F), fontSize: 13, height: 1.5)),
          ),
          Expanded(
            child: ListView.builder(
              itemCount: 9,
              itemBuilder: (context, index) => _SidebarStep(
                index: index, active: index == step, done: index < step, t: t,
                onTap: () => goTo(index)),
            ),
          ),
          const Divider(color: Color(0x22FFFFFF)),
          Text('${t('signedIn')}  ${session.user?.email ?? ''}',
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(color: Color(0xFFC9CDB0), fontSize: 12.5)),
          const SizedBox(height: 4),
          Text(t('privacyNote'),
              style: const TextStyle(color: Color(0xFF8D9271), fontSize: 12, height: 1.5)),
          const SizedBox(height: 8),
          Wrap(
            alignment: WrapAlignment.spaceBetween,
            children: [
              TextButton.icon(
                onPressed: () => goTo(8),
                style: TextButton.styleFrom(foregroundColor: const Color(0xFFE5E7CE)),
                icon: const Icon(Icons.folder_outlined, size: 18),
                label: Text(t('myCases')),
              ),
              TextButton.icon(
                key: const ValueKey('logout'),
                onPressed: () => session.logout(),
                style: TextButton.styleFrom(foregroundColor: const Color(0xFFE5E7CE)),
                icon: const Icon(Icons.logout, size: 18),
                label: Text(t('logout')),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

class _SidebarStep extends StatelessWidget {
  const _SidebarStep({required this.index, required this.active, required this.done,
      required this.t, required this.onTap});

  final int index;
  final bool active;
  final bool done;
  final AppCopy t;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 2),
      child: InkWell(
        borderRadius: BorderRadius.circular(8),
        onTap: onTap,
        child: AnimatedContainer(
          duration: const Duration(milliseconds: 200),
          padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 8),
          decoration: BoxDecoration(
            color: active ? Colors.white.withValues(alpha: .06) : Colors.transparent,
            borderRadius: BorderRadius.circular(8),
          ),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Container(
                width: 31,
                height: 31,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  color: active
                      ? AppTheme.chestnut
                      : done ? AppTheme.oliveDeep : const Color(0xFF2F3521),
                  border: Border.all(
                      color: active
                          ? const Color(0xFFC3CB9F)
                          : done ? const Color(0xFF7C8657) : const Color(0xFF5C6540)),
                ),
                child: Center(
                  child: Text(done ? '✓' : '${index + 1}',
                      style: TextStyle(
                          color: active ? AppTheme.bark : const Color(0xFFE5E7CE),
                          fontSize: 13,
                          fontWeight: FontWeight.w600)),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(t('stepTitle$index'),
                        style: TextStyle(
                            color: active ? const Color(0xFFFAF8E8) : const Color(0xFFE7E5CC),
                            fontSize: 14,
                            fontWeight: FontWeight.w600)),
                    const SizedBox(height: 2),
                    Text(t('stepDesc$index'),
                        style: const TextStyle(
                            color: Color(0xFF8D9271), fontSize: 12, height: 1.35)),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _MobileNav extends StatelessWidget {
  const _MobileNav({required this.step, required this.t, required this.goTo});

  final int step;
  final AppCopy t;
  final void Function(int) goTo;

  @override
  Widget build(BuildContext context) {
    final session = AppScope.of(context).session;
    return Container(
      color: AppTheme.consoleSoft,
      padding: const EdgeInsets.fromLTRB(14, 10, 8, 8),
      child: Column(
        children: [
          Row(
            children: [
              const Expanded(child: Brand(onDark: true)),
              const LanguageSwitch(onDark: true),
              IconButton(
                tooltip: t('logout'),
                color: const Color(0xFFE5E7CE),
                onPressed: () => session.logout(),
                icon: const Icon(Icons.logout),
              ),
            ],
          ),
          const SizedBox(height: 8),
          SizedBox(
            height: 60,
            child: ListView.builder(
              scrollDirection: Axis.horizontal,
              itemCount: 9,
              itemBuilder: (context, index) {
                final active = index == step;
                return InkWell(
                  onTap: () => goTo(index),
                  child: SizedBox(
                    width: 78,
                    child: Column(
                      children: [
                        Container(
                          width: 28,
                          height: 28,
                          decoration: BoxDecoration(
                            shape: BoxShape.circle,
                            color: active
                                ? AppTheme.chestnut
                                : index < step ? AppTheme.oliveDeep : const Color(0xFF2F3521),
                            border: Border.all(color: const Color(0xFF5C6540)),
                          ),
                          child: Center(
                            child: Text(index < step ? '✓' : '${index + 1}',
                                style: const TextStyle(color: Color(0xFFF5F2DE), fontSize: 12)),
                          ),
                        ),
                        const SizedBox(height: 3),
                        Text(t('stepTitle$index'),
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(
                                color: active ? const Color(0xFFFAF8E8) : const Color(0xFFE7E5CC),
                                fontSize: 10.5)),
                      ],
                    ),
                  ),
                );
              },
            ),
          ),
        ],
      ),
    );
  }
}

class _StepNavigation extends StatelessWidget {
  const _StepNavigation({required this.step, required this.t, required this.goTo});

  final int step;
  final AppCopy t;
  final void Function(int) goTo;

  @override
  Widget build(BuildContext context) {
    const note = TextStyle(color: AppTheme.inkSoft, fontSize: 13);
    final back = step == 0
        ? Text(t('start'), style: note)
        : OutlinedButton.icon(
            onPressed: () => goTo(step - 1),
            icon: const Icon(Icons.chevron_left, size: 18),
            label: Text(t('back')),
          );
    final next = step == 8
        ? Text(t('allSteps'), style: note)
        : FilledButton.icon(
            key: const ValueKey('next-step'),
            onPressed: () => goTo(step + 1),
            icon: const Icon(Icons.chevron_right, size: 18),
            label: Text('${t('continueTo')} "${t('stepTitle${step + 1}')}"'),
          );
    return LayoutBuilder(builder: (context, constraints) {
      if (constraints.maxWidth < 520) {
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [next, const SizedBox(height: 10), back],
        );
      }
      return Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [back, next]);
    });
  }
}

class _SosButton extends StatelessWidget {
  const _SosButton({required this.t, required this.compact, required this.onSos});

  final AppCopy t;
  final bool compact;
  final VoidCallback onSos;

  @override
  Widget build(BuildContext context) {
    final size = compact ? 56.0 : 62.0;
    return Tooltip(
      message: t('sosFeature'),
      child: GestureDetector(
        onDoubleTap: onSos,
        child: Container(
          width: size,
          height: size,
          decoration: BoxDecoration(
            shape: BoxShape.circle,
            color: AppTheme.brick,
            border: Border.all(color: AppTheme.brick.withValues(alpha: .42), width: 5),
            boxShadow: [
              BoxShadow(
                  color: AppTheme.brick.withValues(alpha: .28),
                  blurRadius: 18,
                  offset: const Offset(0, 6)),
            ],
          ),
          child: const Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Icon(Icons.shield_outlined, color: Color(0xFFF8F1E1), size: 20),
              Text('SOS',
                  style: TextStyle(
                      color: Color(0xFFF8F1E1), fontSize: 11, fontWeight: FontWeight.w700)),
            ],
          ),
        ),
      ),
    );
  }
}
