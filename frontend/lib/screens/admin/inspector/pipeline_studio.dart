import 'dart:convert';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import '../../../api/api_client.dart';
import '../../../api/models.dart';
import '../../../api/platform/download.dart';
import '../../../app_scope.dart';
import '../../../l10n/app_copy.dart';
import '../../../theme/app_theme.dart';
import '../admin_console.dart' show PipelineInspector;
import 'detail_views.dart';
import 'inspector_store.dart';
import 'merkle_view.dart';
import 'stage_guide.dart';
import 'visuals.dart';

/// The Pipeline page of the System Console: one page per stage of the evidence
/// pipeline, an overview map, a case explorer, the live test suites and a
/// terminal with the backend log. Runs come from the Pipeline Inspector API,
/// which drives the same service calls as the upload endpoint, one stage at a time.
class PipelineStudio extends StatefulWidget {
  const PipelineStudio({super.key, required this.api, required this.t, this.caseId,
      required this.onPickCase});

  final ApiClient api;
  final AppCopy t;
  final String? caseId;
  final VoidCallback onPickCase;

  @override
  State<PipelineStudio> createState() => _PipelineStudioState();
}

class _PipelineStudioState extends State<PipelineStudio> {
  final store = InspectorStore.instance;
  late String _page = widget.caseId != null ? 'explorer' : 'overview';
  bool _follow = true;
  int _replay = 0;
  int _termSize = 0; // 0 normal, 1 tall, 2 minimised
  final Set<String> _termShow = {'run', 'log'};
  double _scale = 1;
  late String? _explorerCase = widget.caseId;
  final _scroll = ScrollController();

  @override
  void initState() {
    super.initState();
    store.attach(widget.api.baseUrl);
    store.addListener(_changed);
    store.onRunEvent = _onRunEvent;
  }

  @override
  void dispose() {
    store.removeListener(_changed);
    if (store.onRunEvent == _onRunEvent) store.onRunEvent = null;
    store.detach();
    _scroll.dispose();
    super.dispose();
  }

  void _changed() {
    if (mounted) setState(() {});
  }

  void _onRunEvent(Map<String, dynamic> e) {
    final kind = e['kind'];
    if (kind == 'run_started' && _page.startsWith('stage:')) {
      _follow = true;
    }
    if (_follow && _page.startsWith('stage:') && (kind == 'step_status' || kind == 'paused')) {
      final step = e['step'] as String?;
      if (step != null && 'stage:$step' != _page) {
        _page = 'stage:$step';
        if (_scroll.hasClients) _scroll.jumpTo(0);
      }
    }
    if (kind == 'run_failed' && mounted) _toast('Run stopped: ${e['error']}');
  }

  void _go(String page, {bool? follow}) {
    setState(() {
      _page = page;
      final r = store.run;
      _follow = follow ??
          (page.startsWith('stage:') && r != null && 'stage:${r.current}' == page);
    });
    if (_scroll.hasClients) _scroll.jumpTo(0);
  }

  void _toast(String text) {
    if (!mounted) return;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(text), duration: const Duration(seconds: 4)));
  }

  Future<void> _control(String action, {String? step}) async {
    try {
      final meta = await store.control(action, step: step);
      if (action == 'repeat') {
        _toast('Started run ${meta['number']}: it stops just before “${store.title(step)}”.');
        setState(() => _follow = true);
      }
    } catch (e) {
      _toast('$e');
    }
  }

  // ---- build ------------------------------------------------------------------------------

  @override
  Widget build(BuildContext context) {
    final isUrdu = AppScope.of(context).language.isUrdu;
    return Directionality(
      textDirection: TextDirection.ltr,
      child: LayoutBuilder(builder: (context, c) {
        final compact = c.maxWidth < 1040;
        final termHeight = switch (_termSize) {
          _ when !store.hasData => 38.0,
          1 => 380.0,
          2 => 38.0,
          _ => 210.0,
        };
        return Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            _Rail(
              compact: compact,
              store: store,
              page: _page,
              onGo: (p) => _go(p),
              onNewRun: _openNewRun,
            ),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  if (store.hasData && (_page == 'overview' || _page.startsWith('stage:')))
                    _runBar(),
                  Expanded(
                    child: Container(
                      color: AppTheme.beige,
                      child: MediaQuery(
                        data: MediaQuery.of(context)
                            .copyWith(textScaler: TextScaler.linear(_scale)),
                        child: SingleChildScrollView(
                          controller: _scroll,
                          padding: const EdgeInsets.fromLTRB(28, 24, 28, 40),
                          child: Align(
                            alignment: Alignment.topLeft,
                            child: ConstrainedBox(
                              constraints: const BoxConstraints(maxWidth: 1320),
                              child: _pageBody(isUrdu),
                            ),
                          ),
                        ),
                      ),
                    ),
                  ),
                  AnimatedContainer(
                    duration: const Duration(milliseconds: 220),
                    height: termHeight,
                    child: _terminal(),
                  ),
                ],
              ),
            ),
          ],
        );
      }),
    );
  }

  Widget _pageBody(bool isUrdu) {
    if (_page == 'explorer') return _explorer(isUrdu);
    if (!store.hasData) return _ConnectCard(store: store, onOpenRecording: _openRecording);
    if (_page == 'tests') return _TestsPage(store: store, onToast: _toast);
    if (_page.startsWith('stage:')) return _stagePage(_page.substring(6));
    return _overview();
  }

  // ---- run bar ----------------------------------------------------------------------------

  Widget _runBar() {
    final r = store.run;
    final st = r?.status ?? 'none';
    final live = r != null && !store.offline && const {'paused', 'running', 'created'}.contains(st);
    final viewing = _page.startsWith('stage:') ? _page.substring(6) : null;
    final label = r == null
        ? 'no run'
        : st == 'paused'
            ? 'paused before “${store.title(r.nextStep)}”'
            : st == 'failed'
                ? 'stopped with an error'
                : st;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 9),
      decoration: const BoxDecoration(
        color: AppTheme.paper2,
        border: Border(bottom: BorderSide(color: AppTheme.line)),
      ),
      child: Wrap(
        spacing: 8,
        runSpacing: 8,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          if (store.runOrder.isNotEmpty)
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 10),
              decoration: BoxDecoration(
                color: AppTheme.paper,
                borderRadius: BorderRadius.circular(8),
                border: Border.all(color: AppTheme.line),
              ),
              child: DropdownButtonHideUnderline(
                child: DropdownButton<String>(
                  value: store.selectedRunId,
                  isDense: true,
                  style: const TextStyle(fontSize: 13.5, color: AppTheme.bark),
                  items: [
                    for (final id in store.runOrder)
                      DropdownMenuItem(value: id, child: Text(_runLabel(store.runs[id]!))),
                  ],
                  onChanged: (id) {
                    if (id == null) return;
                    store.selectRun(id);
                    final run = store.run;
                    setState(() => _follow = true);
                    if (_page.startsWith('stage:') && run?.current != null) {
                      _go('stage:${run!.current}', follow: true);
                    }
                  },
                ),
              ),
            ),
          Pill.status(st == 'paused' ? 'paused' : st, label: label),
          if (store.offline) const Pill('replaying a recording', bg: Pal.amberSoft, fg: Pal.amberInk),
          const SizedBox(width: 8),
          _btn('Run next stage', Icons.skip_next_rounded,
              live && st == 'paused' ? () => _control('next') : null, primary: true),
          _btn('Run to the end', Icons.fast_forward_rounded, live ? () => _control('auto') : null),
          _btn('Pause', Icons.pause_rounded, live && st == 'running' ? () => _control('pause') : null,
              tooltip: 'Finish the running stage, then wait'),
          _btn('Repeat stage', Icons.replay_rounded,
              r != null && !store.offline && viewing != null
                  ? () => _control('repeat', step: viewing)
                  : null,
              tooltip: 'Run the stage you are viewing again on the backend (a new run)'),
          _btn('Replay visuals', Icons.slow_motion_video_rounded,
              r != null ? () => setState(() => _replay++) : null,
              tooltip: 'Play this page\'s visuals again without re-running anything'),
          _btn('Stop', Icons.stop_rounded, live ? () => _control('stop') : null, warn: true),
          PopupMenuButton<String>(
            tooltip: 'More',
            icon: const Icon(Icons.more_horiz, color: AppTheme.oliveDeep),
            onSelected: (v) => switch (v) {
              'save' => _saveRecording(),
              'open' => _openRecording(),
              'live' => store.goLive(),
              'bigger' => setState(() => _scale = (_scale + .1).clamp(.8, 1.6)),
              'smaller' => setState(() => _scale = (_scale - .1).clamp(.8, 1.6)),
              _ => null,
            },
            itemBuilder: (context) => [
              if (r != null) const PopupMenuItem(value: 'save', child: Text('Save recording')),
              const PopupMenuItem(value: 'open', child: Text('Open a recording')),
              if (store.offline) const PopupMenuItem(value: 'live', child: Text('Back to live')),
              const PopupMenuItem(value: 'bigger', child: Text('Larger text (A+)')),
              const PopupMenuItem(value: 'smaller', child: Text('Smaller text (A−)')),
            ],
          ),
        ],
      ),
    );
  }

  String _runLabel(RunState r) {
    final m = r.meta;
    final how = m['parent'] != null
        ? 'repeat of ${'${m['parent']}'.replaceAll('run-', 'run ')}'
        : m['existing_case'] != null
            ? 'added to a case'
            : 'new case';
    return 'Run ${r.number ?? r.id}: ${r.filename} ($how)';
  }

  Widget _btn(String label, IconData icon, VoidCallback? onTap,
      {bool primary = false, bool warn = false, String? tooltip}) {
    final style = primary
        ? FilledButton.styleFrom(
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
            visualDensity: VisualDensity.compact)
        : OutlinedButton.styleFrom(
            foregroundColor: warn ? AppTheme.brick : AppTheme.oliveDeep,
            backgroundColor: AppTheme.paper,
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
            visualDensity: VisualDensity.compact);
    final b = primary
        ? FilledButton.icon(style: style, onPressed: onTap, icon: Icon(icon, size: 18), label: Text(label))
        : OutlinedButton.icon(style: style, onPressed: onTap, icon: Icon(icon, size: 18), label: Text(label));
    return tooltip == null ? b : Tooltip(message: tooltip, child: b);
  }

  // ---- overview ---------------------------------------------------------------------------

  Widget _overview() {
    final r = store.run;
    final steps = store.steps;
    final done = r == null ? 0 : steps.where((s) => r.stepStatus[s.id] == 'done').length;
    final totalMs = r == null ? 0 : steps.fold<int>(0, (a, s) => a + (r.stepMs(s.id) ?? 0));
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const _Heading(
          kicker: 'Pipeline overview',
          title: 'Inside the system',
          text: 'What happens to one piece of evidence, stage by stage. Each stage has its own '
              'page with a written explanation, the live output of the backend and visuals you can '
              'play again. Start a run to push a file through the real pipeline.',
        ),
        if (r == null)
          InkCard(
            child: Row(children: [
              const Icon(Icons.play_circle_outline, size: 40, color: AppTheme.leather),
              const SizedBox(width: 14),
              const Expanded(
                child: Text('Nothing has run yet. A run pushes one file through every stage: '
                    'hashing, encryption, IPFS, the custody ledger, OCR, forensics, the classifier, '
                    'severity, the Merkle tree, the blockchain, verification, the summary and the '
                    'tamper test.', style: TextStyle(height: 1.5)),
              ),
              const SizedBox(width: 14),
              FilledButton.icon(
                  onPressed: store.offline ? null : _openNewRun,
                  icon: const Icon(Icons.add),
                  label: const Text('Start a new run')),
            ]),
          )
        else
          InkCard(
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Wrap(spacing: 10, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                Text('Run ${r.number ?? ''}: ${r.filename}',
                    style: const TextStyle(fontFamily: Pal.serif, fontSize: 19, fontWeight: FontWeight.w600)),
                Pill.status(r.status),
                if (r.caseId != null) Chip2(Text('case ${r.caseId!.substring(0, 8)}')),
                Chip2(Text('$done of ${steps.length} stages done')),
                Chip2(Text('$totalMs ms of backend work')),
              ]),
              const SizedBox(height: 12),
              ClipRRect(
                borderRadius: BorderRadius.circular(99),
                child: TweenAnimationBuilder<double>(
                  tween: Tween(begin: 0, end: steps.isEmpty ? 0 : done / steps.length),
                  duration: const Duration(milliseconds: 600),
                  builder: (context, v, _) => LinearProgressIndicator(
                      value: v, minHeight: 9, backgroundColor: AppTheme.sage2, color: AppTheme.leather),
                ),
              ),
            ]),
          ),
        const SizedBox(height: 18),
        _PipelineMap(
          key: ValueKey('map-$_replay'),
          store: store,
          onOpen: (id) => _go('stage:$id'),
        ),
        const SizedBox(height: 18),
        _Services(status: store.status, offline: store.offline),
        const SizedBox(height: 18),
        const InkCard(
          title: 'How to present with this page',
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            _Bullet('Start a new run (left rail). Pick a synthetic sample, choose "pause before every '
                'stage", and the first stage page opens.'),
            _Bullet('Read the explanation, then press "Run next stage": the backend runs that stage '
                'and its output appears as it happens, in the cards and in the terminal.'),
            _Bullet('"Replay visuals" plays a page\'s animations again; "Repeat stage" re-runs the '
                'stage for real on the backend as a new run.'),
            _Bullet('Any finished stage can be opened again from the rail. "Save recording" keeps '
                'a run so it can be replayed later without the backend.'),
            _Bullet('Use synthetic or public research data only: these pages show evidence text, '
                'hashes and model prompts.'),
          ]),
        ),
      ],
    );
  }

  // ---- stage page -------------------------------------------------------------------------

  Widget _stagePage(String id) {
    final r = store.run;
    final steps = store.steps;
    final idx = steps.indexWhere((s) => s.id == id);
    if (idx < 0) return _overview();
    final s = steps[idx];
    final g = guideFor(id);
    final st = r?.stepStatus[id] ?? 'pending';
    final isNext = r != null && r.status == 'paused' && r.nextStep == id;
    final ms = r?.stepMs(id);
    final details = r?.details(id) ?? const <Map<String, dynamic>>[];
    final logs = [
      for (final e in r?.logs(id) ?? const <Map<String, dynamic>>[])
        TermLine((e['t'] as num?)?.toInt() ?? 0, '${e['tag']}', '${e['text']}', 'run')
    ];
    final statusPill = isNext
        ? Pill.status('paused', label: 'waiting: press Run next stage')
        : switch (st) {
            'done' => Pill.status('done', label: 'done in ${ms ?? '?'} ms'),
            'running' => Pill.status('running', label: 'running…'),
            'failed' => Pill.status('failed', label: 'failed'),
            'skipped' => Pill.status('skipped', label: 'skipped'),
            'reused' => Pill.status('reused', label: 'reused: this run continues an earlier one'),
            _ => Pill.status('pending', label: 'not reached yet'),
          };
    final where = 'Stage ${idx + 1} of ${steps.length}, '
        '${s.scope == 'case' ? 'for the whole case' : 'for this evidence item'}'
        '${r == null ? '' : '. Run ${r.number}, ${r.filename}'}'
        '${r?.caseId == null ? '' : ', case ${r!.caseId!.substring(0, 8)}'}';

    return Column(
      key: ValueKey('stage-$id'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(where, style: const TextStyle(color: AppTheme.inkSoft, fontSize: 13)),
        const SizedBox(height: 6),
        Row(crossAxisAlignment: CrossAxisAlignment.center, children: [
          Container(
            width: 50,
            height: 50,
            decoration: BoxDecoration(
              color: st == 'done' ? AppTheme.leather : AppTheme.sage,
              borderRadius: BorderRadius.circular(14),
            ),
            child: Icon(g.icon, color: st == 'done' ? Pal.cream : AppTheme.oliveDeep, size: 26),
          ),
          const SizedBox(width: 14),
          Expanded(
            child: Text(s.title,
                style: const TextStyle(
                    fontFamily: Pal.serif, fontSize: 31, fontWeight: FontWeight.w600, height: 1.15)),
          ),
        ]),
        const SizedBox(height: 8),
        Text(s.about, style: const TextStyle(fontSize: 16, color: Color(0xFF4F523E), height: 1.5)),
        const SizedBox(height: 10),
        Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          statusPill,
          if (r?.error != null && st == 'failed') Pill.status('failed', label: r!.error!),
          if (!_follow && r != null && const {'running', 'paused'}.contains(r.status) && r.current != null)
            TextButton.icon(
              onPressed: () => _go('stage:${r.current}', follow: true),
              icon: const Icon(Icons.my_location, size: 16),
              label: const Text('Follow the live stage'),
            ),
        ]),
        const SizedBox(height: 18),
        LayoutBuilder(builder: (context, c) {
          final explain = _ExplainCard(guide: g);
          final side = Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            InkCard(
              title: 'Why it matters',
              color: AppTheme.sage2,
              border: AppTheme.sage,
              child: Text(g.why, style: const TextStyle(height: 1.55)),
            ),
            const SizedBox(height: 14),
            InkCard(
              title: 'What to look at',
              color: const Color(0xFFFAF1DE),
              border: const Color(0xFFEBD9AE),
              child: Text(g.watch, style: const TextStyle(height: 1.55)),
            ),
          ]);
          if (c.maxWidth < 860) {
            return Column(children: [explain, const SizedBox(height: 14), side]);
          }
          return IntrinsicHeight(
            child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Expanded(flex: 3, child: explain),
              const SizedBox(width: 14),
              Expanded(flex: 2, child: side),
            ]),
          );
        }),
        const SizedBox(height: 14),
        ClipRRect(
          borderRadius: BorderRadius.circular(12),
          child: Container(
            color: Pal.bark2,
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              TermChrome(title: 'Backend output for this stage  ·  ${logs.length} line${logs.length == 1 ? '' : 's'}'),
              SizedBox(
                height: logs.isEmpty
                    ? 46
                    : (logs.fold<int>(0, (n, l) => n + 1 + (l.text.length + 32) ~/ 120) * 19.0 + 26)
                        .clamp(60, 260),
                child: TerminalView(
                  key: ValueKey('stage-term-$id-$_replay-${r?.id}'),
                  lines: logs,
                  typewriter: true,
                  emptyText: isNext
                      ? '\$ waiting for "Run next stage"…'
                      : st == 'pending'
                          ? '\$ this stage has not run yet'
                          : '\$ no log lines for this stage',
                ),
              ),
            ]),
          ),
        ),
        const SizedBox(height: 22),
        Row(children: [
          const Text('What the backend did',
              style: TextStyle(fontFamily: Pal.serif, fontSize: 22, fontWeight: FontWeight.w600)),
          const SizedBox(width: 10),
          if (details.isNotEmpty) Chip2(Text('${details.length} result${details.length == 1 ? '' : 's'}')),
          const Spacer(),
          if (details.isNotEmpty)
            TextButton.icon(
              onPressed: () => setState(() => _replay++),
              icon: const Icon(Icons.slow_motion_video_rounded, size: 18),
              label: const Text('Replay visuals'),
            ),
        ]),
        const SizedBox(height: 12),
        if (details.isEmpty)
          _StagePlaceholder(
            isNext: isNext,
            status: st,
            hasRun: r != null,
            onRun: isNext && !store.offline ? () => _control('next') : null,
            onNewRun: store.offline ? null : _openNewRun,
          )
        else
          _DetailGrid(details: details, replay: _replay),
        const SizedBox(height: 26),
        Row(children: [
          if (idx > 0)
            OutlinedButton.icon(
              onPressed: () => _go('stage:${steps[idx - 1].id}'),
              icon: const Icon(Icons.arrow_back, size: 18),
              label: Text(steps[idx - 1].title),
            ),
          const Spacer(),
          if (idx < steps.length - 1)
            OutlinedButton.icon(
              onPressed: () => _go('stage:${steps[idx + 1].id}'),
              icon: const Icon(Icons.arrow_forward, size: 18),
              label: Text(steps[idx + 1].title),
            ),
        ]),
      ],
    );
  }

  // ---- explorer ---------------------------------------------------------------------------

  Widget _explorer(bool isUrdu) {
    final id = _explorerCase;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const _Heading(
          kicker: 'Case explorer',
          title: 'Look inside any case',
          text: 'Any case, including ones uploaded from the app: its custody hash chain, stored '
              'object CIDs, Merkle tree and root history, with independent checks against the '
              'ledger and the blockchain.',
        ),
        _CasePicker(
          api: widget.api,
          selected: id,
          onPick: (c) => setState(() => _explorerCase = c),
        ),
        const SizedBox(height: 16),
        if (id != null) ...[
          if (store.isLive) ...[
            _CaseTree(key: ValueKey('tree-$id-$_replay'), store: store, caseId: id),
            const SizedBox(height: 16),
          ] else
            const Padding(
              padding: EdgeInsets.only(bottom: 16),
              child: InkCard(
                color: AppTheme.sage2,
                border: AppTheme.sage,
                child: Row(children: [
                  Icon(Icons.account_tree_outlined, color: AppTheme.oliveDeep),
                  SizedBox(width: 10),
                  Expanded(
                    child: Text('Connect the inspector (Overview page) to draw this case\'s Merkle '
                        'tree and custody chain here as well.'),
                  ),
                ]),
              ),
            ),
          Directionality(
            textDirection: isUrdu ? TextDirection.rtl : TextDirection.ltr,
            child: PipelineInspector(
              key: ValueKey('inspect-$id'),
              api: widget.api,
              t: widget.t,
              caseId: id,
              onPickCase: widget.onPickCase,
            ),
          ),
        ] else
          InkCard(
            child: Row(children: [
              const Icon(Icons.folder_open_outlined, color: AppTheme.inkSoft),
              const SizedBox(width: 10),
              Expanded(child: Text(widget.t('pickCase'))),
              TextButton(onPressed: widget.onPickCase, child: Text(widget.t('adminCases'))),
            ]),
          ),
      ],
    );
  }

  // ---- terminal ---------------------------------------------------------------------------

  Widget _terminal() {
    final lines = store.terminal.where((l) => _termShow.contains(l.cls)).toList();
    Widget toggle(String cls, String label) {
      final on = _termShow.contains(cls);
      return Padding(
        padding: const EdgeInsets.only(left: 6),
        child: InkWell(
          borderRadius: BorderRadius.circular(6),
          onTap: () => setState(() => on ? _termShow.remove(cls) : _termShow.add(cls)),
          child: Container(
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
            decoration: BoxDecoration(
              color: on ? const Color(0xFF3B4130) : Colors.transparent,
              borderRadius: BorderRadius.circular(6),
              border: Border.all(color: const Color(0xFF4A503A)),
            ),
            child: Row(mainAxisSize: MainAxisSize.min, children: [
              Icon(on ? Icons.check_box : Icons.check_box_outline_blank, size: 13,
                  color: const Color(0xFFCFC9AE)),
              const SizedBox(width: 4),
              Text(label, style: const TextStyle(color: Color(0xFFCFC9AE), fontSize: 12)),
            ]),
          ),
        ),
      );
    }

    Widget small(String label, VoidCallback onTap, {String? tooltip}) => Padding(
          padding: const EdgeInsets.only(left: 6),
          child: Tooltip(
            message: tooltip ?? label,
            child: InkWell(
              onTap: onTap,
              borderRadius: BorderRadius.circular(6),
              child: Container(
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                decoration: BoxDecoration(
                    borderRadius: BorderRadius.circular(6),
                    border: Border.all(color: const Color(0xFF4A503A))),
                child: Text(label, style: const TextStyle(color: Color(0xFFCFC9AE), fontSize: 12)),
              ),
            ),
          ),
        );

    final status = switch (store.connection) {
      Connection.live => ('live', const Color(0xFF9DB36A)),
      Connection.lost => ('reconnecting…', const Color(0xFFE5C07B)),
      Connection.offline => ('recording', const Color(0xFFE5C07B)),
      Connection.connecting => ('connecting…', const Color(0xFFE5C07B)),
      _ => ('not connected', const Color(0xFF77745F)),
    };

    return Container(
      decoration: const BoxDecoration(
        color: Pal.bark2,
        border: Border(top: BorderSide(color: AppTheme.olive, width: 3)),
      ),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        TermChrome(
          title: 'Terminal',
          actions: [
            Container(
                width: 8,
                height: 8,
                decoration: BoxDecoration(color: status.$2, shape: BoxShape.circle)),
            const SizedBox(width: 5),
            Text(status.$1, style: TextStyle(color: status.$2, fontSize: 12)),
            const SizedBox(width: 10),
            if (store.hasData) ...[
              toggle('run', 'pipeline'),
              toggle('log', 'backend log'),
              toggle('test', 'tests'),
              small('Clear', store.clearTerminal),
              small(_termSize == 1 ? 'Smaller' : _termSize == 2 ? 'Open' : 'Taller',
                  () => setState(() => _termSize = (_termSize + 1) % 3),
                  tooltip: 'Change the terminal height'),
            ],
          ],
        ),
        if (store.hasData && _termSize != 2) Expanded(child: TerminalView(lines: lines)),
      ]),
    );
  }

  // ---- dialogs ----------------------------------------------------------------------------

  Future<void> _openNewRun() async {
    if (store.offline) {
      _toast('Go back to live (menu, Back to live) to start runs.');
      return;
    }
    if (!store.isLive) {
      _go('overview');
      _toast('Connect the inspector first.');
      return;
    }
    final started = await showDialog<bool>(
      context: context,
      builder: (context) => _NewRunDialog(store: store, currentCase: store.run?.caseId),
    );
    if (started == true) _go('stage:${store.steps.isEmpty ? 'receive' : store.steps.first.id}', follow: true);
  }

  Future<void> _saveRecording() async {
    try {
      final rec = await store.exportRun();
      final r = store.run!;
      final name = 'fardnama-run-${r.number}-${r.filename.replaceAll(RegExp(r'[^\w.-]+'), '_')}.json';
      await saveBytes(utf8.encode(jsonEncode(rec)), name, 'application/json');
      _toast('Saved $name');
    } catch (e) {
      _toast('Could not save: $e');
    }
  }

  Future<void> _openRecording() async {
    FilePickerResult? result;
    try {
      result = await FilePicker.platform.pickFiles(
          type: FileType.custom, allowedExtensions: const ['json'], withData: true);
    } catch (_) {
      return;
    }
    final bytes = result?.files.single.bytes;
    if (bytes == null) return;
    try {
      store.openRecording(Map<String, dynamic>.from(jsonDecode(utf8.decode(bytes)) as Map));
      _go('overview');
    } catch (e) {
      _toast('$e');
    }
  }
}

// ---- rail -----------------------------------------------------------------------------------

class _Rail extends StatelessWidget {
  const _Rail({required this.compact, required this.store, required this.page, required this.onGo,
      required this.onNewRun});

  final bool compact;
  final InspectorStore store;
  final String page;
  final void Function(String page) onGo;
  final VoidCallback onNewRun;

  @override
  Widget build(BuildContext context) {
    final r = store.run;
    final steps = store.steps;
    final width = compact ? 76.0 : 278.0;
    final items = <Widget>[
      _RailItem(
        compact: compact,
        selected: page == 'overview',
        icon: Icons.dashboard_outlined,
        title: 'Overview',
        subtitle: 'the whole pipeline at a glance',
        onTap: () => onGo('overview'),
      ),
    ];
    String? scope;
    for (final (i, s) in steps.indexed) {
      if (s.scope != scope && !compact) {
        scope = s.scope;
        items.add(Padding(
          padding: const EdgeInsets.fromLTRB(14, 14, 14, 4),
          child: Text(scope == 'case' ? 'FOR THE WHOLE CASE' : 'FOR EACH EVIDENCE ITEM',
              style: const TextStyle(color: Color(0xFF8C8A74), fontSize: 10.5, letterSpacing: 1.2,
                  fontWeight: FontWeight.w700)),
        ));
      }
      var st = r?.stepStatus[s.id] ?? 'pending';
      if (r != null && r.status == 'paused' && r.nextStep == s.id) st = 'next';
      final ms = r?.stepMs(s.id);
      final sub = switch (st) {
        'done' => ms != null ? '$ms ms' : 'done',
        'running' => 'running…',
        'failed' => 'failed',
        'skipped' => 'skipped',
        'reused' => 'reused from an earlier run',
        'next' => 'next: waiting for you',
        _ => guideFor(s.id).short,
      };
      items.add(_RailItem(
        compact: compact,
        selected: page == 'stage:${s.id}',
        number: i + 1,
        status: st,
        icon: guideFor(s.id).icon,
        title: s.title,
        subtitle: sub,
        last: i == steps.length - 1,
        onTap: () => onGo('stage:${s.id}'),
      ));
    }
    if (!compact) items.add(const Padding(padding: EdgeInsets.only(top: 10), child: Divider(color: Pal.railLine)));
    items.addAll([
      _RailItem(
        compact: compact,
        selected: page == 'explorer',
        icon: Icons.manage_search_outlined,
        title: 'Case explorer',
        subtitle: 'tree, chain and checks of any case',
        onTap: () => onGo('explorer'),
      ),
      _RailItem(
        compact: compact,
        selected: page == 'tests',
        icon: Icons.science_outlined,
        title: 'Live tests',
        subtitle: 'the automated test suites, run now',
        onTap: () => onGo('tests'),
      ),
    ]);

    return Container(
      width: width,
      color: AppTheme.bark,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (!compact)
          Container(
            padding: const EdgeInsets.fromLTRB(18, 16, 18, 12),
            decoration: const BoxDecoration(border: Border(bottom: BorderSide(color: Pal.railLine))),
            child: const Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text('Pipeline',
                  style: TextStyle(fontFamily: Pal.serif, color: Pal.cream, fontSize: 21,
                      fontWeight: FontWeight.w600)),
              SizedBox(height: 4),
              Text('What happens to one piece of evidence, stage by stage.',
                  style: TextStyle(color: Color(0xFFBDB89F), fontSize: 12.5, height: 1.4)),
            ]),
          ),
        if (!compact && store.isLive) _ServiceDots(status: store.status),
        Expanded(
          child: ListView(padding: const EdgeInsets.fromLTRB(8, 8, 8, 12), children: items),
        ),
        Container(
          padding: EdgeInsets.all(compact ? 8 : 14),
          decoration: const BoxDecoration(border: Border(top: BorderSide(color: Pal.railLine))),
          child: compact
              ? IconButton(
                  tooltip: 'Start a new run',
                  onPressed: store.isLive ? onNewRun : null,
                  color: Pal.cream,
                  icon: const Icon(Icons.add_circle_outline))
              : Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  FilledButton.icon(
                    onPressed: store.isLive ? onNewRun : null,
                    icon: const Icon(Icons.add),
                    label: const Text('Start a new run'),
                  ),
                  const SizedBox(height: 8),
                  Text(
                    switch (store.connection) {
                      Connection.live => 'Live: the backend streams every stage here.',
                      Connection.lost => 'Connection lost, retrying…',
                      Connection.offline => 'Replaying a recording: no backend needed.',
                      Connection.connecting => 'Connecting…',
                      _ => 'Not connected to the inspector.',
                    },
                    style: const TextStyle(color: Pal.railText, fontSize: 12),
                  ),
                ]),
        ),
      ]),
    );
  }
}

class _RailItem extends StatelessWidget {
  const _RailItem({
    required this.compact,
    required this.selected,
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.onTap,
    this.number,
    this.status,
    this.last = false,
  });

  final bool compact;
  final bool selected;
  final IconData icon;
  final String title;
  final String subtitle;
  final VoidCallback onTap;
  final int? number;
  final String? status;
  final bool last;

  @override
  Widget build(BuildContext context) {
    final st = status;
    final (dotBg, dotBorder, dotFg) = switch (st) {
      'done' => (AppTheme.olive, AppTheme.olive, Pal.cream),
      'running' => (AppTheme.chestnut, AppTheme.chestnut, AppTheme.bark),
      'failed' => (AppTheme.brick, const Color(0xFFA4503F), Pal.cream),
      'next' => (AppTheme.bark, Pal.cream, Pal.cream),
      _ => (AppTheme.bark, const Color(0xFF6B7058), const Color(0xFFCFC9AE)),
    };
    final dashed = st == 'skipped' || st == 'reused';
    Widget dot = Container(
      width: 28,
      height: 28,
      alignment: Alignment.center,
      decoration: BoxDecoration(
        color: dotBg,
        shape: BoxShape.circle,
        border: Border.all(color: dashed ? const Color(0xFF55594A) : dotBorder, width: st == 'next' ? 2 : 1),
        boxShadow: st == 'next' ? const [BoxShadow(color: Color(0xFF4C5338), spreadRadius: 3)] : null,
      ),
      child: number == null
          ? Icon(icon, size: 15, color: const Color(0xFFCFC9AE))
          : st == 'done'
              ? const Icon(Icons.check, size: 15, color: Pal.cream)
              : st == 'failed'
                  ? const Icon(Icons.priority_high, size: 15, color: Pal.cream)
                  : Text('$number', style: TextStyle(color: dotFg, fontSize: 12, fontWeight: FontWeight.w600)),
    );
    if (st == 'running') dot = _Pulse(child: dot);

    final body = compact
        ? Center(child: dot)
        : Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            dot,
            const SizedBox(width: 11),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(title,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                        color: dashed ? Pal.railText : Pal.cream,
                        fontSize: 13.5,
                        fontWeight: dashed ? FontWeight.w500 : FontWeight.w600)),
                Text(subtitle,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                        color: st == 'next' ? const Color(0xFFE5C07B) : Pal.railText, fontSize: 11.5)),
              ]),
            ),
          ]);
    return Tooltip(
      message: compact ? '$title: $subtitle' : '',
      child: Material(
        color: selected ? const Color(0xFF3B4130) : Colors.transparent,
        borderRadius: BorderRadius.circular(9),
        child: InkWell(
          borderRadius: BorderRadius.circular(9),
          hoverColor: const Color(0xFF33382A),
          onTap: onTap,
          child: Padding(
            padding: EdgeInsets.symmetric(horizontal: compact ? 4 : 9, vertical: 7),
            child: body,
          ),
        ),
      ),
    );
  }
}

class _Pulse extends StatefulWidget {
  const _Pulse({required this.child});

  final Widget child;

  @override
  State<_Pulse> createState() => _PulseState();
}

class _PulseState extends State<_Pulse> with SingleTickerProviderStateMixin {
  late final AnimationController _c =
      AnimationController(vsync: this, duration: const Duration(milliseconds: 1200))..repeat(reverse: true);

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AnimatedBuilder(
        animation: _c,
        builder: (context, child) => DecoratedBox(
          decoration: BoxDecoration(shape: BoxShape.circle, boxShadow: [
            BoxShadow(
                color: AppTheme.chestnut.withValues(alpha: .35 * (1 - _c.value)),
                spreadRadius: 6 * _c.value),
          ]),
          child: child,
        ),
        child: widget.child,
      );
}

class _ServiceDots extends StatelessWidget {
  const _ServiceDots({required this.status});

  final Map<String, dynamic> status;

  @override
  Widget build(BuildContext context) {
    final items = [
      ('database', 'Database'), ('storage', 'IPFS'), ('chain', 'Ethereum'),
      ('model', 'Phi-4-mini'), ('classifier', 'Classifier'), ('ocr', 'OCR'),
    ];
    return Container(
      padding: const EdgeInsets.fromLTRB(16, 10, 16, 10),
      decoration: const BoxDecoration(border: Border(bottom: BorderSide(color: Pal.railLine))),
      child: Wrap(spacing: 5, runSpacing: 5, children: [
        for (final (k, label) in items)
          Builder(builder: (context) {
            final d = status[k] as Map?;
            final color = d == null
                ? const Color(0xFF77745F)
                : d['ok'] == true
                    ? const Color(0xFF9DB36A)
                    : const Color(0xFFD17A63);
            return Container(
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
              decoration: BoxDecoration(color: const Color(0xFF353A27), borderRadius: BorderRadius.circular(99)),
              child: Row(mainAxisSize: MainAxisSize.min, children: [
                Container(width: 7, height: 7, decoration: BoxDecoration(color: color, shape: BoxShape.circle)),
                const SizedBox(width: 5),
                Text(label, style: const TextStyle(color: Color(0xFFCFC9AE), fontSize: 11)),
              ]),
            );
          }),
      ]),
    );
  }
}

// ---- overview pieces ------------------------------------------------------------------------

class _Heading extends StatelessWidget {
  const _Heading({required this.kicker, required this.title, required this.text});

  final String kicker;
  final String title;
  final String text;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(bottom: 18),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(kicker.toUpperCase(),
              style: const TextStyle(
                  color: AppTheme.leather, fontSize: 11.5, letterSpacing: 1.4, fontWeight: FontWeight.w700)),
          const SizedBox(height: 4),
          Text(title,
              style: const TextStyle(fontFamily: Pal.serif, fontSize: 31, fontWeight: FontWeight.w600)),
          const SizedBox(height: 6),
          ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 760),
            child: Text(text, style: const TextStyle(color: Color(0xFF4F523E), fontSize: 15.5, height: 1.55)),
          ),
        ]),
      );
}

class _Bullet extends StatelessWidget {
  const _Bullet(this.text);

  final String text;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(bottom: 6),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Padding(
            padding: EdgeInsets.only(top: 7, right: 10),
            child: CircleAvatar(radius: 3, backgroundColor: AppTheme.leather),
          ),
          Expanded(child: Text(text, style: const TextStyle(height: 1.5))),
        ]),
      );
}

/// The thirteen stages as a map: per-item lane and per-case lane, coloured by
/// the selected run's progress. Tap a stage to open its page.
class _PipelineMap extends StatelessWidget {
  const _PipelineMap({super.key, required this.store, required this.onOpen});

  final InspectorStore store;
  final void Function(String id) onOpen;

  @override
  Widget build(BuildContext context) {
    final r = store.run;
    final steps = store.steps;
    Widget lane(String title, String sub, List<(int, StepInfo)> items) => InkCard(
          title: title,
          subtitle: sub,
          child: SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              for (final (k, (i, s)) in items.indexed) ...[
                if (k > 0)
                  Padding(
                    padding: const EdgeInsets.only(top: 26),
                    child: Staged(
                      delay: Duration(milliseconds: 120 * i),
                      builder: (context, t) => SizedBox(
                        width: 30,
                        child: Opacity(
                          opacity: t,
                          child: Icon(Icons.arrow_forward_rounded,
                              size: 20,
                              color: _isDone(r, s.id) ? AppTheme.leather : AppTheme.oliveSoft),
                        ),
                      ),
                    ),
                  ),
                Reveal(
                  delay: Duration(milliseconds: 120 * i),
                  child: _MapNode(
                    number: i + 1,
                    step: s,
                    status: _status(r, s.id),
                    ms: r?.stepMs(s.id),
                    onTap: () => onOpen(s.id),
                  ),
                ),
              ],
            ]),
          ),
        );
    final item = [for (final (i, s) in steps.indexed) if (s.scope != 'case') (i, s)];
    final kase = [for (final (i, s) in steps.indexed) if (s.scope == 'case') (i, s)];
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      lane('For each evidence item', 'Runs once for every file added to a case.', item),
      const Padding(
        padding: EdgeInsets.symmetric(vertical: 6),
        child: Center(
          child: Column(children: [
            Icon(Icons.south_rounded, color: AppTheme.oliveSoft),
            Text('the item joins its case', style: TextStyle(color: AppTheme.inkSoft, fontSize: 12)),
          ]),
        ),
      ),
      lane('For the whole case', 'Runs over every custody event of the case.', kase),
    ]);
  }

  static bool _isDone(RunState? r, String id) => r?.stepStatus[id] == 'done';

  static String _status(RunState? r, String id) {
    if (r == null) return 'pending';
    if (r.status == 'paused' && r.nextStep == id) return 'next';
    return r.stepStatus[id] ?? 'pending';
  }
}

class _MapNode extends StatelessWidget {
  const _MapNode({required this.number, required this.step, required this.status, required this.ms,
      required this.onTap});

  final int number;
  final StepInfo step;
  final String status;
  final int? ms;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final g = guideFor(step.id);
    final (bg, fg, border) = switch (status) {
      'done' => (AppTheme.leather, Pal.cream, AppTheme.leather),
      'running' => (AppTheme.chestnut, AppTheme.bark, AppTheme.chestnut),
      'failed' => (AppTheme.brick, Pal.cream, AppTheme.brick),
      'next' => (Pal.amberSoft, Pal.amberInk, Pal.amber),
      'skipped' || 'reused' => (AppTheme.paper2, AppTheme.inkSoft, AppTheme.line),
      _ => (AppTheme.paper, AppTheme.oliveDeep, AppTheme.oliveSoft),
    };
    Widget circle = Container(
      width: 58,
      height: 58,
      decoration: BoxDecoration(color: bg, shape: BoxShape.circle, border: Border.all(color: border, width: 2)),
      child: Icon(g.icon, color: fg, size: 26),
    );
    if (status == 'running') circle = _Pulse(child: circle);
    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(12),
      child: SizedBox(
        width: 104,
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 4),
          child: Column(children: [
            circle,
            const SizedBox(height: 6),
            Text('$number. ${g.short}',
                textAlign: TextAlign.center,
                style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13)),
            Text(
              switch (status) {
                'done' => '${ms ?? '?'} ms',
                'running' => 'running…',
                'next' => 'next',
                'failed' => 'failed',
                'skipped' => 'skipped',
                'reused' => 'reused',
                _ => '—',
              },
              style: TextStyle(
                  fontSize: 11.5, color: status == 'failed' ? AppTheme.brick : AppTheme.inkSoft),
            ),
          ]),
        ),
      ),
    );
  }
}

class _Services extends StatelessWidget {
  const _Services({required this.status, required this.offline});

  final Map<String, dynamic> status;
  final bool offline;

  @override
  Widget build(BuildContext context) {
    if (offline) return const SizedBox.shrink();
    String fmt(String k, Map d) => switch (k) {
          'database' => '${d['dialect'] ?? ''} · ${d['cases'] ?? '?'} cases · ${d['custody_events'] ?? '?'} custody events',
          'storage' => d['kind'] == 'local files'
              ? 'local files (development)'
              : '${d['kind'] ?? 'IPFS'} ${d['version'] ?? ''} · ${d['peers'] ?? '?'} peers · routing ${d['routing'] ?? '?'}',
          'chain' => d['status'] == 'connected'
              ? 'chain ${d['chain_id']} · block ${d['block']} · registry ${shortH('${d['registry']}', 6)}'
              : '${d['status'] ?? ''} ${d['detail'] ?? d['error'] ?? ''}',
          'model' => d['reachable'] == true
              ? (d['model_available'] == true ? 'ready · ${d['url'] ?? ''}' : 'reachable, model not pulled')
              : 'offline (the summary is optional)',
          'classifier' => d['ok'] == true
              ? '${d['name']} ${d['version']} · dataset ${d['dataset_version']}'
              : '${d['detail'] ?? 'missing'}',
          'ocr' => d['ok'] == true ? 'Tesseract ${d['tesseract_version'] ?? ''}' : 'missing',
          _ => '',
        };
    final items = [
      ('database', 'Database', Icons.storage_outlined),
      ('storage', 'Private IPFS', Icons.hub_outlined),
      ('chain', 'Ethereum (Anvil)', Icons.link),
      ('model', 'Phi-4-mini (Ollama)', Icons.auto_stories_outlined),
      ('classifier', 'Classifier', Icons.label_outline),
      ('ocr', 'OCR', Icons.text_snippet_outlined),
    ];
    return InkCard(
      title: 'The services behind the pipeline',
      subtitle: 'Checked every 20 seconds.',
      child: Wrap(spacing: 12, runSpacing: 12, children: [
        for (final (k, label, icon) in items)
          Builder(builder: (context) {
            final d = status[k] as Map?;
            final ok = d?['ok'] == true;
            return Container(
              width: 250,
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: d == null ? AppTheme.paper2 : (ok ? AppTheme.okSoft : AppTheme.failSoft),
                borderRadius: BorderRadius.circular(10),
                border: Border.all(
                    color: d == null ? AppTheme.line : (ok ? AppTheme.ok : AppTheme.brick).withValues(alpha: .35)),
              ),
              child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Icon(icon, size: 20, color: d == null ? AppTheme.inkSoft : (ok ? AppTheme.ok : AppTheme.brick)),
                const SizedBox(width: 10),
                Expanded(
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text(label, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 13.5)),
                    Text(d == null ? 'checking…' : fmt(k, d),
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(color: AppTheme.inkSoft, fontSize: 12)),
                  ]),
                ),
              ]),
            );
          }),
      ]),
    );
  }
}

// ---- stage page pieces ----------------------------------------------------------------------

class _ExplainCard extends StatelessWidget {
  const _ExplainCard({required this.guide});

  final StageGuide guide;

  @override
  Widget build(BuildContext context) => InkCard(
        title: 'What happens here',
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(guide.what, style: const TextStyle(fontSize: 15, height: 1.6)),
          const SizedBox(height: 12),
          for (final (i, step) in guide.how.indexed)
            Padding(
              padding: const EdgeInsets.only(bottom: 7),
              child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Container(
                  width: 22,
                  height: 22,
                  margin: const EdgeInsets.only(right: 10, top: 1),
                  alignment: Alignment.center,
                  decoration: const BoxDecoration(color: AppTheme.sage, shape: BoxShape.circle),
                  child: Text('${i + 1}',
                      style: const TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700, color: AppTheme.oliveDeep)),
                ),
                Expanded(child: Text(step, style: const TextStyle(height: 1.5))),
              ]),
            ),
        ]),
      );
}

class _StagePlaceholder extends StatelessWidget {
  const _StagePlaceholder({required this.isNext, required this.status, required this.hasRun,
      this.onRun, this.onNewRun});

  final bool isNext;
  final String status;
  final bool hasRun;
  final VoidCallback? onRun;
  final VoidCallback? onNewRun;

  @override
  Widget build(BuildContext context) {
    final text = !hasRun
        ? 'No run yet. Start one and this page fills in as the backend works.'
        : isNext
            ? 'The run is paused just before this stage. Read the explanation above, then run it.'
            : switch (status) {
                'pending' => 'This stage has not run in this run yet.',
                'reused' => 'This stage ran in the earlier run; its results were reused.',
                'running' => 'Running: the results appear here as the backend reports them…',
                _ => 'Waiting for output…',
              };
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 26),
      decoration: BoxDecoration(
        color: AppTheme.paper,
        borderRadius: BorderRadius.circular(13),
        border: Border.all(color: AppTheme.line),
      ),
      child: Column(children: [
        Icon(isNext ? Icons.play_circle_fill_rounded : status == 'running' ? Icons.hourglass_top : Icons.hourglass_empty,
            size: 42, color: isNext ? AppTheme.leather : AppTheme.oliveSoft),
        const SizedBox(height: 8),
        Text(text, textAlign: TextAlign.center, style: const TextStyle(color: AppTheme.inkSoft, fontSize: 15)),
        if (status == 'running') ...[
          const SizedBox(height: 12),
          const SizedBox(width: 220, child: LinearProgressIndicator(color: AppTheme.leather)),
        ],
        if (onRun != null) ...[
          const SizedBox(height: 14),
          FilledButton.icon(
              onPressed: onRun, icon: const Icon(Icons.skip_next_rounded), label: const Text('Run this stage')),
        ] else if (!hasRun && onNewRun != null) ...[
          const SizedBox(height: 14),
          FilledButton.icon(onPressed: onNewRun, icon: const Icon(Icons.add), label: const Text('Start a new run')),
        ],
      ]),
    );
  }
}

/// Wide cards take a full row; the others are paired two per row on wide screens.
class _DetailGrid extends StatelessWidget {
  const _DetailGrid({required this.details, required this.replay});

  final List<Map<String, dynamic>> details;
  final int replay;

  @override
  Widget build(BuildContext context) => LayoutBuilder(builder: (context, c) {
        final two = c.maxWidth >= 980;
        final rows = <Widget>[];
        final pending = <Widget>[];
        void flush() {
          if (pending.isEmpty) return;
          if (pending.length == 1) {
            rows.add(pending.first);
          } else {
            rows.add(Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Expanded(child: pending[0]),
              const SizedBox(width: 14),
              Expanded(child: pending[1]),
            ]));
          }
          pending.clear();
        }

        for (final (i, e) in details.indexed) {
          final card = Reveal(
            key: ValueKey('${e['seq']}-$replay'),
            delay: Duration(milliseconds: 280 * i),
            child: DetailCard(key: ValueKey('card-${e['seq']}-$replay'), event: e),
          );
          if (!two || DetailCard.isWide(e) || e['view'] == 'tree') {
            flush();
            rows.add(card);
          } else {
            pending.add(card);
            if (pending.length == 2) flush();
          }
        }
        flush();
        return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          for (final (i, w) in rows.indexed) ...[if (i > 0) const SizedBox(height: 14), w],
        ]);
      });
}

// ---- connect --------------------------------------------------------------------------------

class _ConnectCard extends StatefulWidget {
  const _ConnectCard({required this.store, required this.onOpenRecording});

  final InspectorStore store;
  final VoidCallback onOpenRecording;

  @override
  State<_ConnectCard> createState() => _ConnectCardState();
}

class _ConnectCardState extends State<_ConnectCard> {
  final _ctrl = TextEditingController();
  bool _hide = true;

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  void _submit() {
    if (_ctrl.text.trim().isEmpty) return;
    widget.store.connect(_ctrl.text.trim());
  }

  @override
  Widget build(BuildContext context) {
    final s = widget.store;
    final (msg, bad) = switch (s.connection) {
      Connection.disabled => (
          'The inspector is switched off on this server. Set INSPECTOR_TOKEN in the server\'s .env '
              'and restart the backend.',
          true
        ),
      Connection.unauthorized => ('That token was not accepted. Check INSPECTOR_TOKEN in .env.', true),
      Connection.lost => (s.connectionError ?? 'Cannot reach the backend.', true),
      _ => (null, false),
    };
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const _Heading(
        kicker: 'Pipeline',
        title: 'Inside the system',
        text: 'Watch one piece of evidence travel through every stage of the backend: hashing, '
            'encryption, private IPFS, the custody ledger, OCR, forensics, the classifier, '
            'severity, the Merkle tree, Ethereum anchoring, verification, the SLM summarizer and '
            'a tamper test, each on its own page.',
      ),
      ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 720),
        child: InkCard(
          title: 'Connect the Pipeline Inspector',
          subtitle: 'A demonstration tool, separate from operator sign-in.',
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            const Text(
              'Runs are driven by the backend\'s Pipeline Inspector, which is on only when the server '
              'has INSPECTOR_TOKEN set. Enter that value to connect. It is kept in memory for this '
              'session only. The inspector shows evidence text, hashes and model prompts, so use it '
              'with synthetic or public research data only.',
              style: TextStyle(height: 1.55),
            ),
            const SizedBox(height: 14),
            TextField(
              key: const ValueKey('inspector-token'),
              controller: _ctrl,
              obscureText: _hide,
              autocorrect: false,
              enableSuggestions: false,
              onSubmitted: (_) => _submit(),
              decoration: InputDecoration(
                labelText: 'Inspector token',
                border: const OutlineInputBorder(),
                suffixIcon: IconButton(
                  icon: Icon(_hide ? Icons.visibility_outlined : Icons.visibility_off_outlined),
                  onPressed: () => setState(() => _hide = !_hide),
                ),
              ),
            ),
            if (msg != null) ...[
              const SizedBox(height: 10),
              Text(msg, style: TextStyle(color: bad ? AppTheme.brick : AppTheme.inkSoft)),
            ],
            const SizedBox(height: 14),
            Wrap(spacing: 10, runSpacing: 10, children: [
              FilledButton.icon(
                key: const ValueKey('inspector-connect'),
                onPressed: s.connection == Connection.connecting ? null : _submit,
                icon: s.connection == Connection.connecting
                    ? const SizedBox(
                        width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white))
                    : const Icon(Icons.power_settings_new),
                label: const Text('Connect'),
              ),
              OutlinedButton.icon(
                onPressed: widget.onOpenRecording,
                icon: const Icon(Icons.folder_open_outlined),
                label: const Text('Replay a saved recording'),
              ),
            ]),
            const SizedBox(height: 10),
            const Text(
              'Tip: flutter run --dart-define=INSPECTOR_TOKEN=… connects automatically. The Case '
              'explorer works without the inspector.',
              style: TextStyle(color: AppTheme.inkSoft, fontSize: 12.5),
            ),
          ]),
        ),
      ),
    ]);
  }
}

// ---- explorer pieces ------------------------------------------------------------------------

class _CasePicker extends StatefulWidget {
  const _CasePicker({required this.api, required this.selected, required this.onPick});

  final ApiClient api;
  final String? selected;
  final void Function(String id) onPick;

  @override
  State<_CasePicker> createState() => _CasePickerState();
}

class _CasePickerState extends State<_CasePicker> {
  List<AdminCase>? _cases;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final cases = await widget.api.adminCases();
      if (!mounted) return;
      setState(() => _cases = cases);
      if (widget.selected == null && cases.isNotEmpty) widget.onPick(cases.first.caseId);
    } catch (_) {
      if (mounted) setState(() => _cases = const []);
    }
  }

  @override
  Widget build(BuildContext context) {
    final cases = _cases;
    if (cases == null) return const LinearProgressIndicator(color: AppTheme.leather);
    if (cases.isEmpty) return const SizedBox.shrink();
    final ids = cases.map((c) => c.caseId).toSet();
    return Row(children: [
      const Text('Case  ', style: TextStyle(fontWeight: FontWeight.w600)),
      Flexible(
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 2),
          decoration: BoxDecoration(
            color: AppTheme.paper,
            borderRadius: BorderRadius.circular(9),
            border: Border.all(color: AppTheme.line),
          ),
          child: DropdownButtonHideUnderline(
            child: DropdownButton<String>(
              isExpanded: true,
              value: ids.contains(widget.selected) ? widget.selected : null,
              hint: const Text('Choose a case'),
              items: [
                for (final c in cases)
                  DropdownMenuItem(
                    value: c.caseId,
                    child: Text(
                      '${c.caseId}  ·  ${c.itemCount} item${c.itemCount == 1 ? '' : 's'}, '
                      '${c.eventCount} events',
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(fontFamily: AppTheme.mono, fontSize: 13),
                    ),
                  ),
              ],
              onChanged: (v) => v == null ? null : widget.onPick(v),
            ),
          ),
        ),
      ),
    ]);
  }
}

class _CaseTree extends StatefulWidget {
  const _CaseTree({super.key, required this.store, required this.caseId});

  final InspectorStore store;
  final String caseId;

  @override
  State<_CaseTree> createState() => _CaseTreeState();
}

class _CaseTreeState extends State<_CaseTree> {
  Map<String, dynamic>? _snap;
  Object? _error;

  @override
  void initState() {
    super.initState();
    widget.store.caseSnapshot(widget.caseId).then((s) {
      if (mounted) setState(() => _snap = s);
    }, onError: (Object e) {
      if (mounted) setState(() => _error = e);
    });
  }

  @override
  Widget build(BuildContext context) {
    if (_error != null) {
      return InkCard(child: Text('$_error', style: const TextStyle(color: AppTheme.brick)));
    }
    final c = _snap;
    if (c == null) {
      return const InkCard(
          child: Row(children: [
        SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2)),
        SizedBox(width: 12),
        Text('Reading the ledger and asking the chain…'),
      ]));
    }
    final events = [for (final e in (c['events'] as List)) Map<String, dynamic>.from(e as Map)];
    final levels = [
      for (final l in (c['levels'] as List)) [for (final n in l as List) Map<String, dynamic>.from(n as Map)]
    ];
    final verify = Map<String, dynamic>.from(c['verify'] as Map);
    final chain = c['chain_check'] as Map?;
    final checks = <Map<String, dynamic>>[
      {'label': 'Custody chains, sequence and stored roots verify', 'ok': verify['ok']},
      for (final p in (verify['problems'] as List? ?? const [])) {'label': '$p', 'ok': false},
      if (chain != null) {'label': '${chain['checked'] ?? 0} anchored root(s) match the blockchain', 'ok': chain['ok']},
      if (chain != null) for (final p in (chain['problems'] as List? ?? const [])) {'label': '$p', 'ok': false},
    ];
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Reveal(child: InkCard(title: 'Verification right now', child: ChecksList(checks: checks))),
      const SizedBox(height: 14),
      Reveal(
        delay: const Duration(milliseconds: 200),
        child: InkCard(
          title: 'Merkle tree (${events.length} leaves)',
          subtitle: 'Tap a leaf to see the sibling hashes that prove it.',
          trailing: const Pill('Merkle', bg: AppTheme.sage2),
          child: MerkleTreeView(levels: levels, events: events),
        ),
      ),
      const SizedBox(height: 14),
      Reveal(
        delay: const Duration(milliseconds: 400),
        child: InkCard(
          title: 'All custody events',
          trailing: const Pill('custody ledger', bg: AppTheme.sage2),
          child: EventsChain(
            events: events,
            formula: 'entry = SHA-256( prev_entry ‖ len(stage) ‖ stage ‖ output_hash ‖ ts_ms )',
          ),
        ),
      ),
      const SizedBox(height: 14),
      Reveal(
        delay: const Duration(milliseconds: 600),
        child: InkCard(
          title: 'Root history (append-only)',
          child: RootsList(roots: [for (final r in (c['roots'] as List)) Map<String, dynamic>.from(r as Map)]),
        ),
      ),
    ]);
  }
}

// ---- tests ----------------------------------------------------------------------------------

class _TestsPage extends StatefulWidget {
  const _TestsPage({required this.store, required this.onToast});

  final InspectorStore store;
  final void Function(String) onToast;

  @override
  State<_TestsPage> createState() => _TestsPageState();
}

class _TestsPageState extends State<_TestsPage> {
  @override
  void initState() {
    super.initState();
    if (!widget.store.offline && widget.store.tests.suites.isEmpty) {
      widget.store.loadSuites().catchError((Object _) => <Map<String, dynamic>>[]);
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = widget.store.tests;
    final c = t.counts;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const _Heading(
        kicker: 'Live tests',
        title: 'The project\'s own tests, run now',
        text: 'The automated test suites run on this machine with a cleaned environment and '
            'temporary databases, so they never touch the evidence shown in the pipeline.',
      ),
      if (widget.store.offline)
        const InkCard(child: Text('Test suites are not available in a recording.'))
      else
        Wrap(spacing: 12, runSpacing: 12, children: [
          for (final s in t.suites)
            Container(
              width: 300,
              padding: const EdgeInsets.all(14),
              decoration: BoxDecoration(
                color: AppTheme.paper,
                borderRadius: BorderRadius.circular(12),
                border: Border.all(color: AppTheme.line),
              ),
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                Text('${s['title']}',
                    style: const TextStyle(fontFamily: Pal.serif, fontSize: 15.5, fontWeight: FontWeight.w600)),
                const SizedBox(height: 4),
                Text(((s['files'] as List?) ?? const []).join(' ').isEmpty ? 'tests/' : (s['files'] as List).join(' '),
                    maxLines: 3,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(fontFamily: AppTheme.mono, fontSize: 11, color: AppTheme.inkSoft)),
                const SizedBox(height: 10),
                Align(
                  alignment: Alignment.centerLeft,
                  child: s['available'] == true
                      ? FilledButton.icon(
                          onPressed: t.running
                              ? null
                              : () => widget.store
                                  .runSuite('${s['id']}')
                                  .catchError((Object e) => widget.onToast('$e')),
                          icon: const Icon(Icons.play_arrow_rounded, size: 18),
                          label: const Text('Run these tests'))
                      : const OutlinedButton(onPressed: null, child: Text('Not available here')),
                ),
              ]),
            ),
        ]),
      const SizedBox(height: 18),
      if (c != null)
        Wrap(spacing: 22, crossAxisAlignment: WrapCrossAlignment.end, children: [
          _score('${c['passed'] ?? 0}', 'passed', AppTheme.leather),
          _score('${c['failed'] ?? 0}', 'failed', AppTheme.brick),
          _score('${c['skipped'] ?? 0}', 'skipped', AppTheme.inkSoft),
          Padding(
            padding: const EdgeInsets.only(bottom: 6),
            child: Text(t.done ?? 'running…', style: const TextStyle(color: AppTheme.inkSoft)),
          ),
        ]),
      const SizedBox(height: 10),
      ClipRRect(
        borderRadius: BorderRadius.circular(12),
        child: Container(
          color: Pal.bark2,
          height: 420,
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            const TermChrome(title: 'pytest'),
            Expanded(
              child: TerminalView(
                lines: t.lines,
                showTime: false,
                emptyText: 'Choose a suite above; its output streams here line by line.',
              ),
            ),
          ]),
        ),
      ),
    ]);
  }

  Widget _score(String n, String label, Color color) => Row(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.baseline,
        textBaseline: TextBaseline.alphabetic,
        children: [
          Text(n, style: TextStyle(fontFamily: Pal.serif, fontSize: 32, fontWeight: FontWeight.w600, color: color)),
          const SizedBox(width: 6),
          Text(label),
        ],
      );
}

// ---- new run --------------------------------------------------------------------------------

class _NewRunDialog extends StatefulWidget {
  const _NewRunDialog({required this.store, this.currentCase});

  final InspectorStore store;
  final String? currentCase;

  @override
  State<_NewRunDialog> createState() => _NewRunDialogState();
}

class _NewRunDialogState extends State<_NewRunDialog> {
  List<Map<String, dynamic>>? _samples;
  List<Map<String, dynamic>> _cases = const [];
  String? _sample;
  PlatformFile? _file;
  String _case = '';
  bool _summary = true;
  bool _tamper = true;
  bool _auto = false;
  double _pace = 900;
  bool _busy = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    widget.store.samples().then((s) {
      if (mounted) setState(() => _samples = s);
    }, onError: (Object _) {
      if (mounted) setState(() => _samples = const []);
    });
    widget.store.cases().then((c) {
      if (mounted) setState(() => _cases = c);
    }, onError: (Object _) {});
  }

  Future<void> _pick() async {
    try {
      final result = await FilePicker.platform.pickFiles(withData: true);
      final f = result?.files.single;
      if (f?.bytes != null) {
        setState(() {
          _file = f;
          _sample = null;
        });
      }
    } catch (_) {}
  }

  Future<void> _start() async {
    if (_file == null && _sample == null) {
      setState(() => _error = 'Choose a sample or a file first.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.store.startRun(
        sample: _sample,
        fileBytes: _file?.bytes,
        fileName: _file?.name,
        caseId: _case,
        includeSummary: _summary,
        includeTamper: _tamper,
        auto: _auto,
        paceMs: _pace.round(),
      );
      if (mounted) Navigator.of(context).pop(true);
    } catch (e) {
      if (mounted) {
        setState(() {
          _busy = false;
          _error = 'Could not start: $e';
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final samples = _samples;
    return Dialog(
      backgroundColor: AppTheme.paper,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 780, maxHeight: 720),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(24, 22, 24, 18),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, mainAxisSize: MainAxisSize.min, children: [
            const Text('Start a new run',
                style: TextStyle(fontFamily: Pal.serif, fontSize: 25, fontWeight: FontWeight.w600)),
            const SizedBox(height: 4),
            const Text('Pick a synthetic sample or choose a file. Use synthetic or public research data '
                'only: these pages show evidence text and hashes.', style: TextStyle(color: AppTheme.inkSoft)),
            const SizedBox(height: 14),
            Flexible(
              child: SingleChildScrollView(
                child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  if (samples == null)
                    const LinearProgressIndicator(color: AppTheme.leather)
                  else if (samples.isEmpty)
                    const Text('No samples found on the server. Choose a file below.',
                        style: TextStyle(color: AppTheme.inkSoft))
                  else
                    Wrap(spacing: 8, runSpacing: 8, children: [
                      for (final s in samples)
                        InkWell(
                          borderRadius: BorderRadius.circular(10),
                          onTap: () => setState(() {
                            _sample = '${s['name']}';
                            _file = null;
                          }),
                          child: Container(
                            width: 230,
                            padding: const EdgeInsets.all(10),
                            decoration: BoxDecoration(
                              color: _sample == s['name'] ? AppTheme.sage : AppTheme.paper2,
                              borderRadius: BorderRadius.circular(10),
                              border: Border.all(
                                  color: _sample == s['name'] ? AppTheme.leather : AppTheme.line,
                                  width: _sample == s['name'] ? 1.6 : 1),
                            ),
                            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                              Text('${s['name']}',
                                  style: const TextStyle(fontFamily: AppTheme.mono, fontSize: 12.5,
                                      fontWeight: FontWeight.w600)),
                              const SizedBox(height: 2),
                              Text(
                                  '${s['note'] ?? ''}'.isNotEmpty
                                      ? '${s['note']}'
                                      : '${((s['size_bytes'] as num? ?? 0) / 1024).toStringAsFixed(0)} KB',
                                  maxLines: 2,
                                  overflow: TextOverflow.ellipsis,
                                  style: const TextStyle(fontSize: 12, color: AppTheme.inkSoft)),
                            ]),
                          ),
                        ),
                    ]),
                  const SizedBox(height: 12),
                  Container(
                    padding: const EdgeInsets.all(12),
                    decoration: BoxDecoration(
                      color: AppTheme.sage2,
                      borderRadius: BorderRadius.circular(10),
                      border: Border.all(color: AppTheme.oliveSoft),
                    ),
                    child: Row(children: [
                      const Icon(Icons.upload_file, color: AppTheme.oliveDeep),
                      const SizedBox(width: 10),
                      Expanded(child: Text(_file == null ? 'Or use your own file' : 'File: ${_file!.name}')),
                      OutlinedButton(onPressed: _pick, child: const Text('Choose a file')),
                    ]),
                  ),
                  const SizedBox(height: 14),
                  DropdownButtonFormField<String>(
                    initialValue: _case,
                    isExpanded: true,
                    decoration: const InputDecoration(labelText: 'Case', border: OutlineInputBorder()),
                    items: [
                      const DropdownMenuItem(value: '', child: Text('Open a new case')),
                      for (final c in _cases)
                        DropdownMenuItem(
                          value: '${c['case_id']}',
                          child: Text(
                            'Add to case ${'${c['case_id']}'.substring(0, 8)} (${c['items']} item'
                            '${c['items'] == 1 ? '' : 's'})'
                            '${widget.currentCase == c['case_id'] ? ', the current run\'s case' : ''}',
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                    ],
                    onChanged: (v) => setState(() => _case = v ?? ''),
                  ),
                  const SizedBox(height: 8),
                  Wrap(spacing: 18, children: [
                    _check('Include the SLM summary', _summary, (v) => setState(() => _summary = v)),
                    _check('Include the tamper test', _tamper, (v) => setState(() => _tamper = v)),
                  ]),
                  const SizedBox(height: 8),
                  SegmentedButton<bool>(
                    segments: const [
                      ButtonSegment(value: false, label: Text('Pause before every stage'),
                          icon: Icon(Icons.pan_tool_outlined)),
                      ButtonSegment(value: true, label: Text('Run automatically'),
                          icon: Icon(Icons.fast_forward_outlined)),
                    ],
                    selected: {_auto},
                    onSelectionChanged: (v) => setState(() => _auto = v.first),
                  ),
                  if (_auto) ...[
                    const SizedBox(height: 10),
                    Text('Pause between stages: ${(_pace / 1000).toStringAsFixed(1)} s'),
                    Slider(
                      value: _pace,
                      min: 0,
                      max: 4000,
                      divisions: 40,
                      activeColor: AppTheme.leather,
                      onChanged: (v) => setState(() => _pace = v),
                    ),
                  ],
                  if (_error != null) ...[
                    const SizedBox(height: 8),
                    Text(_error!, style: const TextStyle(color: AppTheme.brick)),
                  ],
                ]),
              ),
            ),
            const SizedBox(height: 14),
            Row(mainAxisAlignment: MainAxisAlignment.end, children: [
              TextButton(onPressed: () => Navigator.of(context).pop(false), child: const Text('Cancel')),
              const SizedBox(width: 8),
              FilledButton.icon(
                onPressed: _busy ? null : _start,
                icon: _busy
                    ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
                    : const Icon(Icons.play_arrow_rounded),
                label: const Text('Start run'),
              ),
            ]),
          ]),
        ),
      ),
    );
  }

  Widget _check(String label, bool value, ValueChanged<bool> onChanged) => Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Checkbox(value: value, activeColor: AppTheme.leather, onChanged: (v) => onChanged(v ?? false)),
          Text(label),
        ],
      );
}
