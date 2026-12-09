import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../../../theme/app_theme.dart';
import 'visuals.dart';

/// The case Merkle tree as the backend computed it (levels of hashes, leaves
/// first). It grows level by level, then lights up the proof path of the
/// selected leaf. Tap a leaf to follow its path; tap any node to read its hash.
///
/// Nothing is hashed here: positions and paths are pure structure (pairs left
/// to right, unpaired last node promoted), every hash shown comes from the server.
class MerkleTreeView extends StatefulWidget {
  const MerkleTreeView({
    super.key,
    required this.levels,
    required this.events,
    this.proofLeaf = -1,
    this.animate = true,
  });

  final List<List<Map<String, dynamic>>> levels;
  final List<Map<String, dynamic>> events;
  final int proofLeaf;
  final bool animate;

  @override
  State<MerkleTreeView> createState() => _MerkleTreeViewState();
}

class _MerkleTreeViewState extends State<MerkleTreeView> {
  late int _leaf = widget.proofLeaf;
  (int, int)? _picked;

  static const nodeW = 92.0, nodeH = 30.0, gap = 106.0, vgap = 80.0, padX = 30.0, top = 22.0;

  List<List<double>> _positions() {
    final levels = widget.levels;
    final pos = <List<double>>[];
    pos.add([for (var i = 0; i < levels[0].length; i++) padX + nodeW / 2 + i * gap]);
    for (var l = 1; l < levels.length; l++) {
      final row = <double>[];
      for (var j = 0; j < levels[l].length; j++) {
        final a = pos[l - 1][2 * j];
        final b = 2 * j + 1 < pos[l - 1].length ? pos[l - 1][2 * j + 1] : null;
        row.add(b == null ? a : (a + b) / 2);
      }
      pos.add(row);
    }
    return pos;
  }

  double _y(int l) => top + (widget.levels.length - 1 - l) * vgap;

  /// Path (level, index) from [leaf] to the root, and the siblings used by its proof.
  (Set<String>, List<(int, int, String)>) _path(int leaf) {
    final path = <String>{};
    final sibs = <(int, int, String)>[];
    if (leaf < 0) return (path, sibs);
    var p = leaf;
    for (var l = 0; l < widget.levels.length; l++) {
      path.add('$l:$p');
      if (l < widget.levels.length - 1) {
        final s = p.isOdd ? p - 1 : p + 1;
        if (s < widget.levels[l].length) sibs.add((l, s, p.isOdd ? 'left' : 'right'));
      }
      p = p ~/ 2;
    }
    return (path, sibs);
  }

  void _tap(Offset local, List<List<double>> pos) {
    for (var l = 0; l < widget.levels.length; l++) {
      for (var j = 0; j < widget.levels[l].length; j++) {
        final r = Rect.fromLTWH(pos[l][j] - nodeW / 2, _y(l), nodeW, nodeH).inflate(4);
        if (r.contains(local)) {
          setState(() {
            _picked = (l, j);
            if (l == 0) _leaf = j;
          });
          return;
        }
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final levels = widget.levels;
    if (levels.isEmpty || levels[0].isEmpty) {
      return const Text('No custody events yet.', style: TextStyle(color: AppTheme.inkSoft));
    }
    final leaves = levels[0].length;
    final width = math.max(560.0, padX * 2 + (leaves - 1) * gap + nodeW);
    final height = top + (levels.length - 1) * vgap + nodeH + 50;
    final pos = _positions();
    final (path, sibs) = _path(_leaf);
    final picked = _picked;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Container(
          decoration: BoxDecoration(
            color: AppTheme.paper2,
            borderRadius: BorderRadius.circular(11),
            border: Border.all(color: AppTheme.line),
          ),
          clipBehavior: Clip.antiAlias,
          child: LayoutBuilder(
            builder: (context, box) => SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: ConstrainedBox(
                constraints: BoxConstraints(minWidth: box.maxWidth),
                child: Center(
                  child: Staged(
                    animate: widget.animate,
                    duration: Duration(milliseconds: 500 + levels.length * 380),
                    curve: Curves.linear,
                    builder: (context, t) => GestureDetector(
                      onTapUp: (d) => _tap(d.localPosition, pos),
                      child: CustomPaint(
                        size: Size(width, height),
                        painter: _TreePainter(
                          levels: levels,
                          events: widget.events,
                          pos: pos,
                          y: _y,
                          path: path,
                          siblings: {for (final s in sibs) '${s.$1}:${s.$2}'},
                          picked: picked == null ? null : '${picked.$1}:${picked.$2}',
                          t: t,
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
        const SizedBox(height: 10),
        const Wrap(spacing: 16, runSpacing: 6, children: [
          _Legend(fill: AppTheme.sage, stroke: AppTheme.leather, label: "this item's events"),
          _Legend(fill: AppTheme.leather, stroke: AppTheme.oliveDeep, label: 'proof path'),
          _Legend(
              fill: AppTheme.paper, stroke: Pal.amber, label: 'sibling in the proof', dashed: true),
          _Legend(
              fill: AppTheme.paper,
              stroke: AppTheme.oliveSoft,
              label: 'promoted unchanged',
              dashed: true),
          _Legend(fill: AppTheme.bark, stroke: AppTheme.bark, label: 'root'),
        ]),
        if (_leaf >= 0) ...[
          const SizedBox(height: 12),
          _ProofPanel(
            leaf: _leaf,
            event: _leaf < widget.events.length ? widget.events[_leaf] : null,
            levels: levels,
            siblings: sibs,
          ),
        ],
        if (picked != null) ...[
          const SizedBox(height: 10),
          _NodeInfo(level: picked.$1, index: picked.$2, levels: levels, events: widget.events),
        ],
      ],
    );
  }
}

class _ProofPanel extends StatelessWidget {
  const _ProofPanel(
      {required this.leaf, required this.event, required this.levels, required this.siblings});

  final int leaf;
  final Map<String, dynamic>? event;
  final List<List<Map<String, dynamic>>> levels;
  final List<(int, int, String)> siblings;

  @override
  Widget build(BuildContext context) {
    final ev = event;
    const mono = TextStyle(fontFamily: AppTheme.mono, fontSize: 12, color: AppTheme.bark);
    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: AppTheme.sage2,
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: AppTheme.sage),
      ),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(
          'Proof for leaf $leaf'
          '${ev == null ? '' : ' (#${ev['case_seq']} ${ev['stage']}, ${ev['subject'] ?? ''})'}: '
          '${siblings.length} sibling hash${siblings.length == 1 ? '' : 'es'} for '
          '${levels[0].length} leaves',
          style: const TextStyle(fontWeight: FontWeight.w600, color: AppTheme.oliveDeep),
        ),
        const SizedBox(height: 6),
        for (final (i, s) in siblings.indexed)
          Padding(
            padding: const EdgeInsets.only(bottom: 3),
            child: Row(children: [
              SizedBox(
                  width: 120,
                  child: Text('${i + 1}. level ${s.$1}, ${s.$3}',
                      style: const TextStyle(fontSize: 12, color: AppTheme.inkSoft))),
              Expanded(child: SelectableText(levels[s.$1][s.$2]['h'] as String, style: mono)),
            ]),
          ),
        if (siblings.isEmpty)
          const Text('A single-leaf tree: the leaf is the root.',
              style: TextStyle(fontSize: 12.5, color: AppTheme.inkSoft)),
        const SizedBox(height: 4),
        const Text(
          'At each level the verifier hashes the running value with the sibling on the stated side; '
          'after the last sibling the result must equal the root.',
          style: TextStyle(fontSize: 12, color: AppTheme.inkSoft),
        ),
      ]),
    );
  }
}

class _NodeInfo extends StatelessWidget {
  const _NodeInfo(
      {required this.level, required this.index, required this.levels, required this.events});

  final int level;
  final int index;
  final List<List<Map<String, dynamic>>> levels;
  final List<Map<String, dynamic>> events;

  @override
  Widget build(BuildContext context) {
    final n = levels[level][index];
    final isRoot = level == levels.length - 1;
    final ev = level == 0 && index < events.length ? events[index] : null;
    final what = isRoot
        ? 'Root'
        : level == 0
            ? 'Leaf $index = SHA-256(0x00 ‖ case_salt ‖ entry_hash)'
            : 'Level $level node $index = SHA-256(0x01 ‖ left ‖ right)';
    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: AppTheme.paper,
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: AppTheme.line),
      ),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(what, style: const TextStyle(fontWeight: FontWeight.w600)),
        if (n['promoted'] == true)
          const Text('Promoted unchanged: it had no partner on the level below.',
              style: TextStyle(fontSize: 12.5, color: AppTheme.inkSoft)),
        if (ev != null)
          Text(
              'Custody event #${ev['case_seq']} ${ev['stage']} (${ev['subject'] ?? ''}), '
              'entry ${shortH(ev['entry_hash'] as String?, 8)}',
              style: const TextStyle(fontSize: 12.5, color: AppTheme.inkSoft)),
        const SizedBox(height: 4),
        SelectableText(n['h'] as String,
            style: const TextStyle(fontFamily: AppTheme.mono, fontSize: 12.5)),
      ]),
    );
  }
}

class _Legend extends StatelessWidget {
  const _Legend(
      {required this.fill, required this.stroke, required this.label, this.dashed = false});

  final Color fill;
  final Color stroke;
  final String label;
  final bool dashed;

  @override
  Widget build(BuildContext context) => Row(mainAxisSize: MainAxisSize.min, children: [
        CustomPaint(size: const Size(16, 11), painter: _Box(fill, stroke, dashed)),
        const SizedBox(width: 6),
        Text(label, style: const TextStyle(fontSize: 12, color: AppTheme.inkSoft)),
      ]);
}

class _Box extends CustomPainter {
  _Box(this.fill, this.stroke, this.dashed);

  final Color fill;
  final Color stroke;
  final bool dashed;

  @override
  void paint(Canvas canvas, Size size) {
    final r = RRect.fromRectAndRadius(Offset.zero & size, const Radius.circular(2));
    canvas.drawRRect(r, Paint()..color = fill);
    final p = Paint()
      ..color = stroke
      ..style = PaintingStyle.stroke
      ..strokeWidth = dashed ? 1.6 : 1;
    if (dashed) {
      _dashRect(canvas, Offset.zero & size, p, 3, 2);
    } else {
      canvas.drawRRect(r, p);
    }
  }

  @override
  bool shouldRepaint(covariant _Box old) => false;
}

void _dashRect(Canvas canvas, Rect r, Paint p, double dash, double gap) {
  final path = Path()..addRRect(RRect.fromRectAndRadius(r, const Radius.circular(7)));
  for (final metric in path.computeMetrics()) {
    var d = 0.0;
    while (d < metric.length) {
      canvas.drawPath(metric.extractPath(d, math.min(d + dash, metric.length)), p);
      d += dash + gap;
    }
  }
}

class _TreePainter extends CustomPainter {
  _TreePainter({
    required this.levels,
    required this.events,
    required this.pos,
    required this.y,
    required this.path,
    required this.siblings,
    required this.picked,
    required this.t,
  });

  final List<List<Map<String, dynamic>>> levels;
  final List<Map<String, dynamic>> events;
  final List<List<double>> pos;
  final double Function(int) y;
  final Set<String> path;
  final Set<String> siblings;
  final String? picked;
  final double t;

  static const w = _MerkleTreeViewState.nodeW, h = _MerkleTreeViewState.nodeH;

  /// 0..1 visibility of level [l]; the proof path lights up after the last level.
  double _lv(int l) => ((t * (levels.length + 1)) - l).clamp(0.0, 1.0);
  double get _pathT => ((t * (levels.length + 1)) - levels.length).clamp(0.0, 1.0);

  @override
  void paint(Canvas canvas, Size size) {
    // dotted paper background
    final dot = Paint()..color = const Color(0xFFE6DFC7);
    for (var x = 9.0; x < size.width; x += 18) {
      for (var yy = 9.0; yy < size.height; yy += 18) {
        canvas.drawCircle(Offset(x, yy), 1, dot);
      }
    }

    // edges
    for (var l = 1; l < levels.length; l++) {
      final vis = _lv(l);
      if (vis <= 0) continue;
      for (var j = 0; j < levels[l].length; j++) {
        for (final c in [2 * j, 2 * j + 1]) {
          if (c >= pos[l - 1].length) continue;
          final onPath = path.contains('$l:$j') && path.contains('${l - 1}:$c');
          final x1 = pos[l][j], y1 = y(l) + h, x2 = pos[l - 1][c], y2 = y(l - 1);
          final curve = Path()
            ..moveTo(x2, y2)
            ..cubicTo(x2, (y1 + y2) / 2, x1, (y1 + y2) / 2, x1, y1);
          final metric = curve.computeMetrics().first;
          final drawn = metric.extractPath(0, metric.length * vis);
          canvas.drawPath(
              drawn,
              Paint()
                ..color = const Color(0xFFCFC6A6)
                ..style = PaintingStyle.stroke
                ..strokeWidth = 1.3);
          if (onPath && _pathT > 0) {
            canvas.drawPath(
                metric.extractPath(0, metric.length * _pathT),
                Paint()
                  ..color = AppTheme.leather
                  ..style = PaintingStyle.stroke
                  ..strokeCap = StrokeCap.round
                  ..strokeWidth = 3);
          }
        }
      }
    }

    // nodes
    for (var l = 0; l < levels.length; l++) {
      final vis = _lv(l);
      if (vis <= 0) continue;
      for (var j = 0; j < levels[l].length; j++) {
        final n = levels[l][j];
        final key = '$l:$j';
        final isRoot = l == levels.length - 1;
        final ev = l == 0 && j < events.length ? events[j] : null;
        final onPath = path.contains(key) && !isRoot && _pathT > .2;
        final isSib = siblings.contains(key) && _pathT > .2;
        final focus = ev != null && ev['focus'] == true;
        final promoted = n['promoted'] == true;
        final scale = .6 + .4 * vis;
        final cx = pos[l][j], top = y(l);
        final rect =
            Rect.fromCenter(center: Offset(cx, top + h / 2), width: w * scale, height: h * scale);
        final rr = RRect.fromRectAndRadius(rect, const Radius.circular(7));

        Color fill = AppTheme.paper, stroke = AppTheme.oliveSoft, text = AppTheme.bark;
        if (focus) {
          fill = AppTheme.sage;
          stroke = AppTheme.leather;
        }
        if (onPath) {
          fill = AppTheme.leather;
          stroke = AppTheme.oliveDeep;
          text = Pal.cream;
        }
        if (isRoot) {
          fill = AppTheme.bark;
          stroke = AppTheme.bark;
          text = Pal.cream;
        }
        if (picked == key) {
          canvas.drawRRect(rr.inflate(4), Paint()..color = Pal.amber.withValues(alpha: .25 * vis));
        }
        if (isRoot && _pathT > 0) {
          canvas.drawRRect(
              rr.inflate(3 + 4 * _pathT),
              Paint()
                ..color = AppTheme.leather.withValues(alpha: .18 * _pathT)
                ..maskFilter = const MaskFilter.blur(BlurStyle.normal, 4));
        }
        canvas.drawRRect(rr, Paint()..color = fill.withValues(alpha: vis));
        final sp = Paint()
          ..color = (isSib ? Pal.amber : stroke).withValues(alpha: vis)
          ..style = PaintingStyle.stroke
          ..strokeWidth = isSib ? 2 : 1;
        if (isSib || promoted) {
          _dashRect(canvas, rect, sp, isSib ? 4 : 2, 3);
        } else {
          canvas.drawRRect(rr, sp);
        }
        _text(
            canvas,
            (n['h'] as String).substring(0, 8),
            Offset(cx, top + h / 2),
            TextStyle(
                fontFamily: AppTheme.mono,
                fontSize: 11,
                color: text.withValues(alpha: vis),
                fontWeight: isRoot ? FontWeight.w700 : FontWeight.w500));
        if (ev != null) {
          _text(
              canvas,
              '#${ev['case_seq']} ${ev['stage']}',
              Offset(cx, top + h + 12),
              TextStyle(
                  fontSize: 10.5,
                  fontWeight: FontWeight.w600,
                  color: AppTheme.oliveDeep.withValues(alpha: vis)));
          _text(canvas, '${ev['subject'] ?? ''}', Offset(cx, top + h + 26),
              TextStyle(fontSize: 10.5, color: AppTheme.inkSoft.withValues(alpha: vis)));
        }
        if (isRoot) {
          _text(canvas, 'root', Offset(cx + w / 2 + 18, top + h / 2),
              TextStyle(fontSize: 11, color: AppTheme.inkSoft.withValues(alpha: vis)));
        }
      }
    }
  }

  void _text(Canvas canvas, String s, Offset center, TextStyle style) {
    final tp = TextPainter(text: TextSpan(text: s, style: style), textDirection: TextDirection.ltr)
      ..layout();
    tp.paint(canvas, center - Offset(tp.width / 2, tp.height / 2));
  }

  @override
  bool shouldRepaint(covariant _TreePainter old) =>
      old.t != t || old.picked != picked || old.path != path || old.levels != levels;
}
