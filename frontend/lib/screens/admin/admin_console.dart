import 'dart:async';

import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../../api/models.dart';
import '../../app_scope.dart';
import '../../l10n/app_copy.dart';
import '../../theme/app_theme.dart';
import '../../widgets/common.dart';
import '../../widgets/layout.dart';
import 'inspector/pipeline_studio.dart';

/// System Console for operators. It only ever shows integrity metadata:
/// hashes, CIDs, Merkle roots and anchors. The admin API returns no
/// decrypted evidence, text, classification, summaries or reports.
class AdminConsole extends StatefulWidget {
  const AdminConsole({super.key, this.livePollInterval = const Duration(seconds: 5)});

  final Duration livePollInterval;

  @override
  State<AdminConsole> createState() => _AdminConsoleState();
}

class _AdminConsoleState extends State<AdminConsole> {
  int _tab = 0;
  String? _inspectCase;

  void _inspect(String caseId) => setState(() {
        _inspectCase = caseId;
        _tab = 2;
      });

  @override
  Widget build(BuildContext context) {
    final scope = AppScope.of(context);
    return ListenableBuilder(
      listenable: scope.language,
      builder: (context, _) {
        final t = scope.language.copy;
        final tabs = [
          (Icons.monitor_heart_outlined, t('adminHealth')),
          (Icons.table_rows_outlined, t('adminCases')),
          (Icons.account_tree_outlined, t('adminInspector')),
          (Icons.sensors, t('adminLive')),
        ];
        final api = scope.api;
        final body = switch (_tab) {
          0 => HealthBoard(api: api, t: t),
          1 => CasesTable(api: api, t: t, onInspect: _inspect),
          2 => PipelineStudio(
              key: ValueKey('studio-$_inspectCase'), api: api, t: t, caseId: _inspectCase,
              onPickCase: () => setState(() => _tab = 1)),
          _ => LiveView(api: api, t: t, interval: widget.livePollInterval),
        };
        return Scaffold(
          key: const ValueKey('admin-console'),
          backgroundColor: AppTheme.paper2,
          body: Column(
            children: [
              Container(
                color: AppTheme.console,
                padding: const EdgeInsets.symmetric(horizontal: 22, vertical: 12),
                child: Row(
                  children: [
                    Brand(onDark: true, subtitle: t('consoleTitle')),
                    const SizedBox(width: 18),
                    Expanded(
                      child: SingleChildScrollView(
                        scrollDirection: Axis.horizontal,
                        child: Row(children: [
                          for (var i = 0; i < tabs.length; i++)
                            Padding(
                              padding: const EdgeInsetsDirectional.only(end: 6),
                              child: TextButton.icon(
                                key: ValueKey('admin-tab-$i'),
                                style: TextButton.styleFrom(
                                  foregroundColor:
                                      i == _tab ? Colors.white : const Color(0xFFAEB48F),
                                  backgroundColor: i == _tab
                                      ? Colors.white.withValues(alpha: .1)
                                      : Colors.transparent,
                                ),
                                onPressed: () => setState(() => _tab = i),
                                icon: Icon(tabs[i].$1, size: 18),
                                label: Text(tabs[i].$2),
                              ),
                            ),
                        ]),
                      ),
                    ),
                    const LanguageSwitch(onDark: true),
                    const SizedBox(width: 10),
                    IconButton(
                      key: const ValueKey('logout'),
                      tooltip: t('logout'),
                      color: const Color(0xFFF5F2DE),
                      onPressed: scope.session.logout,
                      icon: const Icon(Icons.logout),
                    ),
                  ],
                ),
              ),
              Container(
                width: double.infinity,
                color: AppTheme.consoleSoft,
                padding: const EdgeInsets.symmetric(horizontal: 22, vertical: 7),
                child: Row(children: [
                  const Icon(Icons.visibility_off_outlined, size: 16, color: Color(0xFFD8DDB8)),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(t('operatorView'),
                        key: const ValueKey('operator-note'),
                        style: const TextStyle(color: Color(0xFFD8DDB8), fontSize: 13)),
                  ),
                  Text(scope.session.user?.email ?? '',
                      style: const TextStyle(color: Color(0xFFAEB48F), fontSize: 12.5)),
                ]),
              ),
              Expanded(
                // The pipeline page lays itself out full height (rail, pages, terminal).
                child: _tab == 2
                    ? body
                    : SingleChildScrollView(
                        padding: const EdgeInsets.all(24),
                        child: Center(
                          child: ConstrainedBox(
                            constraints: const BoxConstraints(maxWidth: 1180),
                            child: body,
                          ),
                        ),
                      ),
              ),
            ],
          ),
        );
      },
    );
  }
}

/// Loads [load] once (and on retry), showing a skeleton then [builder].
class _Loader<T> extends StatefulWidget {
  const _Loader({super.key, required this.load, required this.builder, required this.t});

  final Future<T> Function() load;
  final Widget Function(T data, VoidCallback reload) builder;
  final AppCopy t;

  @override
  State<_Loader<T>> createState() => _LoaderState<T>();
}

class _LoaderState<T> extends State<_Loader<T>> {
  T? _data;
  Object? _error;

  @override
  void initState() {
    super.initState();
    _reload();
  }

  Future<void> _reload() async {
    setState(() => _error = null);
    try {
      final data = await widget.load();
      if (mounted) setState(() => _data = data);
    } catch (error) {
      if (mounted) setState(() => _error = error);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_error != null) {
      return ErrorBanner(
          message: friendlyError(widget.t, _error!), onRetry: _reload, retryLabel: widget.t('retry'));
    }
    final data = _data;
    if (data == null) return const _Panel(child: SkeletonList(rows: 4));
    return widget.builder(data, _reload);
  }
}

class _Panel extends StatelessWidget {
  const _Panel({super.key, required this.child, this.title});

  final Widget child;
  final String? title;

  @override
  Widget build(BuildContext context) {
    return Container(
      margin: const EdgeInsets.only(bottom: 16),
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: AppTheme.paper,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: AppTheme.line),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (title != null) ...[
            Text(title!,
                style: const TextStyle(
                    color: AppTheme.bark, fontSize: 17, fontWeight: FontWeight.w600)),
            const SizedBox(height: 12),
          ],
          child,
        ],
      ),
    );
  }
}

String _ago(AppCopy t, int? ms) {
  if (ms == null || ms == 0) return '—';
  return formatDate(DateTime.fromMillisecondsSinceEpoch(ms), seconds: true);
}

String _anchorText(AppCopy t, AnchorInfo a) => switch (a.status) {
      'anchored' => '${t('block')} ${a.blockNumber ?? '?'}',
      'pending' => t('anchorPending'),
      _ => t('anchorDisabled'),
    };

StageState _anchorState(AnchorInfo a) => switch (a.status) {
      'anchored' => StageState.ok,
      'pending' => StageState.warn,
      _ => StageState.off,
    };

// ---- health board -------------------------------------------------------------------------

class HealthBoard extends StatelessWidget {
  const HealthBoard({super.key, required this.api, required this.t});

  final ApiClient api;
  final AppCopy t;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        PageHeading(title: t('adminHealth'), description: t('adminHealthDesc')),
        _Loader<AdminHealth>(
          t: t,
          load: api.adminHealth,
          builder: (health, reload) => Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Align(
                alignment: AlignmentDirectional.centerEnd,
                child: TextButton.icon(
                    onPressed: reload,
                    icon: const Icon(Icons.refresh, size: 18),
                    label: Text(t('refresh'))),
              ),
              Wrap(
                spacing: 16,
                runSpacing: 16,
                children: [for (final tile in health.tiles) _HealthTile(tile: tile, t: t)],
              ),
            ],
          ),
        ),
      ],
    );
  }
}

class _HealthTile extends StatelessWidget {
  const _HealthTile({required this.tile, required this.t});

  final HealthTile tile;
  final AppCopy t;

  @override
  Widget build(BuildContext context) {
    final state = tile.ok ? StageState.ok : StageState.fail;
    final details = tile.details.entries.where((e) => e.key != 'ok').toList();
    return Container(
      key: ValueKey('health-${tile.name}'),
      width: 270,
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(
        color: AppTheme.paper,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: state.color.withValues(alpha: .5), width: 1.5),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(children: [
            Icon(state.icon, color: state.color),
            const SizedBox(width: 8),
            Expanded(
              child: Text(t('tile_${tile.name}'),
                  style: const TextStyle(
                      color: AppTheme.bark, fontSize: 16, fontWeight: FontWeight.w600)),
            ),
            StatusPill(label: t(tile.ok ? 'up' : 'down'), state: state),
          ]),
          const SizedBox(height: 10),
          for (final e in details)
            Padding(
              padding: const EdgeInsets.only(bottom: 3),
              child: Text('${e.key.replaceAll('_', ' ')}: ${e.value}',
                  overflow: TextOverflow.ellipsis,
                  maxLines: 2,
                  style: const TextStyle(color: AppTheme.inkSoft, fontSize: 12.5)),
            ),
        ],
      ),
    );
  }
}

// ---- cases table ----------------------------------------------------------------------------

class CasesTable extends StatelessWidget {
  const CasesTable({super.key, required this.api, required this.t, required this.onInspect});

  final ApiClient api;
  final AppCopy t;
  final void Function(String caseId) onInspect;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        PageHeading(title: t('adminCases'), description: t('adminCasesDesc')),
        _Loader<List<AdminCase>>(
          t: t,
          load: api.adminCases,
          builder: (cases, reload) => _Panel(
            child: cases.isEmpty
                ? EmptyState(icon: Icons.folder_open_outlined, title: t('noCasesYet'))
                : SingleChildScrollView(
                    scrollDirection: Axis.horizontal,
                    child: DataTable(
                      key: const ValueKey('cases-table'),
                      headingTextStyle: const TextStyle(
                          color: AppTheme.bark, fontWeight: FontWeight.w700, fontSize: 13),
                      columns: [
                        DataColumn(label: Text(t('case'))),
                        DataColumn(label: Text(t('owner'))),
                        DataColumn(label: Text(t('created'))),
                        DataColumn(label: Text(t('itemsCol')), numeric: true),
                        DataColumn(label: Text(t('eventsCol')), numeric: true),
                        DataColumn(label: Text(t('severityTitle'))),
                        DataColumn(label: Text(t('latestRoot'))),
                        DataColumn(label: Text(t('anchor'))),
                        const DataColumn(label: SizedBox()),
                      ],
                      rows: [
                        for (final c in cases)
                          DataRow(cells: [
                            DataCell(Text(shortId(c.caseId),
                                style: const TextStyle(fontFamily: AppTheme.mono))),
                            DataCell(Text(c.owner ?? '—',
                                style: const TextStyle(fontFamily: AppTheme.mono))),
                            DataCell(Text(formatDate(c.createdAt))),
                            DataCell(Text('${c.itemCount}')),
                            DataCell(Text('${c.eventCount}')),
                            DataCell(Text(c.severityLevel == null ? '—' : t('sev_${c.severityLevel}'))),
                            DataCell(Text(shortHash(c.latestRoot),
                                style: const TextStyle(fontFamily: AppTheme.mono))),
                            DataCell(StatusPill(
                                label: _anchorText(t, c.anchor), state: _anchorState(c.anchor))),
                            DataCell(TextButton(
                              key: ValueKey('inspect-${c.caseId}'),
                              onPressed: () => onInspect(c.caseId),
                              child: Text(t('inspect')),
                            )),
                          ]),
                      ],
                    ),
                  ),
          ),
        ),
      ],
    );
  }
}

// ---- pipeline inspector ---------------------------------------------------------------------

class PipelineInspector extends StatefulWidget {
  const PipelineInspector({super.key, required this.api, required this.t, required this.caseId,
      required this.onPickCase});

  final ApiClient api;
  final AppCopy t;
  final String? caseId;
  final VoidCallback onPickCase;

  @override
  State<PipelineInspector> createState() => _PipelineInspectorState();
}

class _PipelineInspectorState extends State<PipelineInspector> {
  VerifyResult? _ledger;
  VerifyResult? _chain;
  Object? _ledgerError;
  Object? _chainError;
  bool _busyLedger = false;
  bool _busyChain = false;

  AppCopy get t => widget.t;

  Future<void> _verifyLedger() async {
    setState(() {
      _busyLedger = true;
      _ledgerError = null;
    });
    try {
      final r = await widget.api.verifyLedger(widget.caseId!);
      if (mounted) setState(() => _ledger = r);
    } catch (e) {
      if (mounted) setState(() => _ledgerError = e);
    } finally {
      if (mounted) setState(() => _busyLedger = false);
    }
  }

  Future<void> _verifyChain() async {
    setState(() {
      _busyChain = true;
      _chainError = null;
    });
    try {
      final r = await widget.api.verifyChain(widget.caseId!);
      if (mounted) setState(() => _chain = r);
    } catch (e) {
      if (mounted) setState(() => _chainError = e);
    } finally {
      if (mounted) setState(() => _busyChain = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final heading = PageHeading(title: t('adminInspector'), description: t('adminInspectorDesc'));
    final id = widget.caseId;
    if (id == null) {
      return Column(children: [
        heading,
        _Panel(
          child: EmptyState(
            icon: Icons.account_tree_outlined,
            title: t('pickCase'),
            action: FilledButton(onPressed: widget.onPickCase, child: Text(t('adminCases'))),
          ),
        ),
      ]);
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        heading,
        _Panel(
          title: t('verifyPanel'),
          child: Wrap(
            spacing: 24,
            runSpacing: 16,
            children: [
              _verifyColumn(
                key: 'verify-ledger',
                label: t('verifyLedger'),
                busy: _busyLedger,
                onPressed: _verifyLedger,
                error: _ledgerError,
                badge: _ledger == null
                    ? null
                    : PassFailBadge(
                        label: t(_ledger!.ok == true ? 'ledgerPass' : 'ledgerFail'),
                        state: _ledger!.ok == true ? StageState.ok : StageState.fail,
                        detail: _ledger!.ok == true
                            ? t('eventsChecked').replaceAll('{n}', '${_ledger!.checked}')
                            : _ledger!.problems.join('\n'),
                      ),
              ),
              _verifyColumn(
                key: 'verify-chain',
                label: t('verifyChain'),
                busy: _busyChain,
                onPressed: _verifyChain,
                error: _chainError,
                badge: _chain == null ? null : _chainBadge(_chain!),
              ),
            ],
          ),
        ),
        _Loader<CasePipeline>(
          key: ValueKey('pipeline-$id-${_ledger.hashCode}'),
          t: t,
          load: () => widget.api.casePipeline(id),
          builder: (p, _) => _PipelineDetail(pipeline: p, t: t),
        ),
      ],
    );
  }

  Widget _chainBadge(VerifyResult r) {
    if (r.status == 'disabled') {
      return PassFailBadge(label: t('chainDisabled'), state: StageState.off,
          detail: r.detail ?? t('anchorDisabled'));
    }
    if (r.status == 'unreachable') {
      return PassFailBadge(label: t('chainUnreachable'), state: StageState.warn,
          detail: r.problems.join('\n'));
    }
    final ok = r.ok == true;
    final pending = r.pending.isEmpty
        ? ''
        : '\n${t('rootsPending').replaceAll('{n}', '${r.pending.length}')}';
    return PassFailBadge(
      label: t(ok ? 'chainPass' : 'chainFail'),
      state: ok ? StageState.ok : StageState.fail,
      detail: ok
          ? '${t('rootsChecked').replaceAll('{n}', '${r.checked}')}$pending'
          : r.problems.join('\n'),
    );
  }

  Widget _verifyColumn({required String key, required String label, required bool busy,
      required VoidCallback onPressed, Object? error, Widget? badge}) {
    return ConstrainedBox(
      constraints: const BoxConstraints(minWidth: 300, maxWidth: 520),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          FilledButton.icon(
            key: ValueKey(key),
            onPressed: busy ? null : onPressed,
            icon: busy
                ? const SizedBox(width: 16, height: 16,
                    child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white))
                : const Icon(Icons.verified_user_outlined),
            label: Text(label),
          ),
          const SizedBox(height: 12),
          if (error != null) ErrorBanner(message: friendlyError(t, error)),
          if (badge != null) badge,
        ],
      ),
    );
  }
}

class _PipelineDetail extends StatelessWidget {
  const _PipelineDetail({required this.pipeline, required this.t});

  final CasePipeline pipeline;
  final AppCopy t;

  @override
  Widget build(BuildContext context) {
    final p = pipeline;
    const mono = TextStyle(fontFamily: AppTheme.mono, fontSize: 12.5, color: AppTheme.bark);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _Panel(
          child: Wrap(spacing: 24, runSpacing: 8, children: [
            Text('${t('case')} ${p.caseId}', style: mono),
            Text('${t('owner')} ${p.owner ?? '—'}', style: mono),
            StatusPill(label: _anchorText(t, p.anchor), state: _anchorState(p.anchor)),
          ]),
        ),
        _Panel(
          title: t('hashChain'),
          child: Column(
            key: const ValueKey('hash-chain'),
            children: [
              for (var i = 0; i < p.events.length; i++)
                _ChainLink(event: p.events[i], last: i == p.events.length - 1, t: t),
            ],
          ),
        ),
        _Panel(
          title: t('storedObjects'),
          child: p.objects.isEmpty
              ? Text(t('noObjects'), style: const TextStyle(color: AppTheme.inkSoft))
              : Column(children: [
                  for (final o in p.objects)
                    Padding(
                      padding: const EdgeInsets.symmetric(vertical: 5),
                      child: Row(children: [
                        SizedBox(width: 200,
                            child: Text('${o.subject} · ${o.label}',
                                style: const TextStyle(color: AppTheme.bark, fontSize: 13.5))),
                        Expanded(child: HashText(value: o.cid, full: true, copiedLabel: t('copied'))),
                        Text(formatBytes(o.sizeBytes),
                            style: const TextStyle(color: AppTheme.inkSoft, fontSize: 12.5)),
                      ]),
                    ),
                ]),
        ),
        _Panel(
          title: t('rootHistory'),
          child: Column(children: [
            for (final r in p.roots.reversed)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 5),
                child: Row(children: [
                  SizedBox(width: 70, child: Text('#${r.index}', style: mono)),
                  Expanded(child: HashText(value: r.root, full: true, copiedLabel: t('copied'))),
                  SizedBox(width: 90,
                      child: Text(t('eventsN').replaceAll('{n}', '${r.eventCount}'),
                          style: const TextStyle(color: AppTheme.inkSoft, fontSize: 12.5))),
                  StatusPill(
                    label: r.blockNumber != null
                        ? '${t('block')} ${r.blockNumber}'
                        : t('anchorPending'),
                    state: r.blockNumber != null ? StageState.ok : StageState.warn,
                  ),
                ]),
              ),
          ]),
        ),
      ],
    );
  }
}

class _ChainLink extends StatelessWidget {
  const _ChainLink({required this.event, required this.last, required this.t});

  final CustodyEvent event;
  final bool last;
  final AppCopy t;

  @override
  Widget build(BuildContext context) {
    return IntrinsicHeight(
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          SizedBox(
            width: 34,
            child: Column(children: [
              Container(
                width: 26,
                height: 26,
                alignment: Alignment.center,
                decoration: const BoxDecoration(color: AppTheme.sage, shape: BoxShape.circle),
                child: Text('${event.seq}',
                    style: const TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700)),
              ),
              if (!last) Expanded(child: Container(width: 2, color: AppTheme.oliveSoft)),
            ]),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Padding(
              padding: const EdgeInsets.only(bottom: 14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Wrap(spacing: 10, children: [
                    Text(event.stage,
                        style: const TextStyle(
                            color: AppTheme.bark, fontWeight: FontWeight.w700, fontSize: 13.5)),
                    Text(event.subject,
                        style: const TextStyle(color: AppTheme.inkSoft, fontSize: 13)),
                    Text(_ago(t, event.timestampMs),
                        style: const TextStyle(color: AppTheme.inkSoft, fontSize: 12.5)),
                  ]),
                  const SizedBox(height: 3),
                  _hashLine(t('prevHash'), event.prevEntryHash),
                  _hashLine(t('entryHash'), event.entryHash),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _hashLine(String label, String value) => Row(children: [
        SizedBox(width: 90,
            child: Text(label, style: const TextStyle(color: AppTheme.inkSoft, fontSize: 12))),
        Expanded(child: HashText(value: value, size: 12, copiedLabel: t('copied'))),
      ]);
}

// ---- live view --------------------------------------------------------------------------

class LiveView extends StatefulWidget {
  const LiveView({super.key, required this.api, required this.t, required this.interval});

  final ApiClient api;
  final AppCopy t;
  final Duration interval;

  @override
  State<LiveView> createState() => _LiveViewState();
}

class _LiveViewState extends State<LiveView> {
  Timer? _timer;
  List<AdminCase>? _cases;
  CasePipeline? _newest;
  Object? _error;
  DateTime? _lastPoll;
  int _knownEvents = 0;
  int _freshFrom = 1 << 30;

  @override
  void initState() {
    super.initState();
    _poll();
    _timer = Timer.periodic(widget.interval, (_) => _poll());
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _poll() async {
    try {
      final cases = await widget.api.adminCases();
      CasePipeline? newest;
      if (cases.isNotEmpty) {
        final latest = cases.reduce(
            (a, b) => (a.lastEventMs ?? 0) >= (b.lastEventMs ?? 0) ? a : b);
        newest = await widget.api.casePipeline(latest.caseId);
      }
      if (!mounted) return;
      setState(() {
        _error = null;
        _cases = cases;
        _lastPoll = DateTime.now();
        if (newest != null) {
          final changedCase = _newest?.caseId != newest.caseId;
          final count = newest.events.length;
          if (changedCase) {
            _freshFrom = _newest == null ? count : 0;
          } else if (count > _knownEvents) {
            _freshFrom = _knownEvents;
          } else {
            _freshFrom = 1 << 30;
          }
          _knownEvents = count;
        }
        _newest = newest;
      });
    } catch (error) {
      if (mounted) setState(() => _error = error);
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = widget.t;
    final newest = _newest;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        PageHeading(
          title: t('adminLive'),
          description: t('adminLiveDesc'),
          trailing: StatusPill(
            label: _lastPoll == null
                ? t('connecting')
                : '${t('lastPoll')} ${formatDate(_lastPoll, seconds: true)}',
            state: _error == null ? StageState.running : StageState.warn,
            icon: Icons.sensors,
          ),
        ),
        if (_error != null) ErrorBanner(message: friendlyError(t, _error!)),
        if (_cases == null && _error == null) const _Panel(child: SkeletonList()),
        if (_cases != null)
          Wrap(spacing: 16, runSpacing: 16, children: [
            _stat(t('statCases'), '${_cases!.length}'),
            _stat(t('statItems'), '${_cases!.fold<int>(0, (s, c) => s + c.itemCount)}'),
            _stat(t('statEvents'), '${_cases!.fold<int>(0, (s, c) => s + c.eventCount)}'),
            _stat(t('statAnchored'),
                '${_cases!.where((c) => c.anchor.status == 'anchored').length}'),
          ]),
        const SizedBox(height: 16),
        if (newest != null)
          _Panel(
            key: const ValueKey('live-newest'),
            title: '${t('newestCase')} · ${shortId(newest.caseId)}',
            child: Column(children: [
              for (var i = 0; i < newest.events.length; i++)
                _LiveEventRow(
                  key: ValueKey('${newest.caseId}-${newest.events[i].seq}'),
                  event: newest.events[i],
                  fresh: i >= _freshFrom,
                  delay: Duration(milliseconds: 220 * (i - _freshFrom).clamp(0, 30)),
                  t: t,
                ),
            ]),
          )
        else if (_cases != null && _cases!.isEmpty)
          _Panel(child: EmptyState(icon: Icons.sensors_off_outlined, title: t('noCasesYet'))),
      ],
    );
  }

  Widget _stat(String label, String value) => Container(
        width: 200,
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(
          color: AppTheme.paper,
          borderRadius: BorderRadius.circular(14),
          border: Border.all(color: AppTheme.line),
        ),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(value,
              style: const TextStyle(
                  color: AppTheme.bark, fontSize: 28, fontWeight: FontWeight.w700)),
          Text(label, style: const TextStyle(color: AppTheme.inkSoft, fontSize: 13)),
        ]),
      );
}

class _LiveEventRow extends StatefulWidget {
  const _LiveEventRow({super.key, required this.event, required this.fresh, required this.delay,
      required this.t});

  final CustodyEvent event;
  final bool fresh;
  final Duration delay;
  final AppCopy t;

  @override
  State<_LiveEventRow> createState() => _LiveEventRowState();
}

class _LiveEventRowState extends State<_LiveEventRow> {
  late bool _visible = !widget.fresh;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    if (!_visible) {
      _timer = Timer(widget.delay, () {
        if (mounted) setState(() => _visible = true);
      });
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final e = widget.event;
    return AnimatedOpacity(
      duration: const Duration(milliseconds: 350),
      opacity: _visible ? 1 : 0,
      child: AnimatedSlide(
        duration: const Duration(milliseconds: 350),
        offset: _visible ? Offset.zero : const Offset(.04, 0),
        child: Container(
          margin: const EdgeInsets.only(bottom: 6),
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 9),
          decoration: BoxDecoration(
            color: widget.fresh ? AppTheme.okSoft : AppTheme.paper2,
            borderRadius: BorderRadius.circular(9),
          ),
          child: Row(children: [
            SizedBox(width: 40, child: Text('#${e.seq}',
                style: const TextStyle(fontFamily: AppTheme.mono, fontSize: 12.5))),
            SizedBox(width: 150, child: Text(e.stage,
                style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 13))),
            SizedBox(width: 90, child: Text(e.subject,
                style: const TextStyle(color: AppTheme.inkSoft, fontSize: 12.5))),
            Expanded(child: HashText(value: e.entryHash, size: 12, copiedLabel: widget.t('copied'))),
            Text(_ago(widget.t, e.timestampMs),
                style: const TextStyle(color: AppTheme.inkSoft, fontSize: 12)),
          ]),
        ),
      ),
    );
  }
}
