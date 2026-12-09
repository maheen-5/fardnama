import 'dart:convert';
import 'dart:math' as math;
import 'dart:typed_data';

import 'package:flutter/material.dart';

import '../../../theme/app_theme.dart';
import 'merkle_view.dart';
import 'visuals.dart';

/// Renders one `detail` event of a run (the `view` names the backend uses) as
/// an animated card. [animate] replays the card's own visual from the start.
class DetailCard extends StatelessWidget {
  const DetailCard({super.key, required this.event, this.animate = true});

  final Map<String, dynamic> event;
  final bool animate;

  static const _wideViews = {
    'hash', 'events', 'ela', 'tree', 'prompt', 'summary', 'error', 'hexdump', 'compare', 'blob'
  };

  static bool isWide(Map<String, dynamic> e) {
    final view = e['view'];
    if (_wideViews.contains(view)) return true;
    if (view == 'kv') return ((e['data'] as Map?)?['rows'] as List? ?? const []).length > 4;
    if (view == 'tx') return (e['data'] as Map?)?['event'] != null;
    return false;
  }

  Map<String, dynamic> get d => Map<String, dynamic>.from((event['data'] as Map?) ?? const {});

  @override
  Widget build(BuildContext context) {
    final view = '${event['view']}';
    final title = event['title'] as String?;
    final (color, border) = switch (view) {
      'warning' => (const Color(0xFFFAF1DE), const Color(0xFFEBD9AE)),
      'error' => (Pal.brickSoft, const Color(0xFFE5C4B9)),
      _ => (AppTheme.paper, AppTheme.line),
    };
    return InkCard(
      title: title,
      color: color,
      border: border,
      trailing: _viewBadge(view),
      child: _body(view),
    );
  }

  Widget? _viewBadge(String view) {
    final label = switch (view) {
      'hash' => 'SHA-256',
      'blob' => 'AES-256-GCM',
      'events' => 'custody ledger',
      'tree' => 'Merkle',
      'tx' => 'Ethereum',
      'scores' => 'classifier',
      'slm' || 'prompt' || 'summary' => 'SLM',
      'phash' => 'pHash',
      'ela' => 'ELA',
      _ => null,
    };
    return label == null ? null : Pill(label, bg: AppTheme.sage2);
  }

  Widget _body(String view) => switch (view) {
        'note' => _Callout(text: '${d['text']}'),
        'warning' => Text('${d['text']}', style: const TextStyle(height: 1.5)),
        'error' => Text('${d['text']}', style: const TextStyle(color: AppTheme.brick, height: 1.5)),
        'code' => _Code(text: '${d['text']}', animate: animate),
        'text' => _TextBox(text: '${d['text'] ?? ''}', note: d['note'] as String?),
        'image' => _DataImage(src: d['src'] as String?, caption: d['caption'] as String?),
        'kv' => _Kv(rows: (d['rows'] as List?) ?? const [], animate: animate),
        'checks' => ChecksList(
            checks: [for (final c in (d['checks'] as List? ?? const [])) Map<String, dynamic>.from(c as Map)],
            expectFail: d['expect_fail'] == true,
            animate: animate),
        'hexdump' => _HexDump(d: d, animate: animate),
        'hash' => _HashView(d: d, animate: animate),
        'compare' => _Compare(d: d, animate: animate),
        'blob' => _Blob(d: d, animate: animate),
        'events' => EventsChain(
            events: [for (final e in (d['events'] as List? ?? const [])) Map<String, dynamic>.from(e as Map)],
            formula: d['formula'] as String?,
            animate: animate),
        'phash' => _PHash(d: d, animate: animate),
        'similar' => _Similar(d: d),
        'ela' => _Ela(d: d, animate: animate),
        'scores' => _Scores(d: d, animate: animate),
        'severity' => _Severity(d: d, animate: animate),
        'tree' => _Tree(d: d, animate: animate),
        'roots' => RootsList(
            roots: [for (final r in (d['roots'] as List? ?? const [])) Map<String, dynamic>.from(r as Map)]),
        'tx' => _Tx(d: d, animate: animate),
        'disclosure' => _Disclosure(d: d, animate: animate),
        'prompt' => _Prompt(d: d),
        'slm' => _Slm(d: d, animate: animate),
        'summary' => _Summary(d: d),
        _ => _Callout(text: d['text']?.toString() ?? jsonEncode(d)),
      };
}

// ---- small pieces ---------------------------------------------------------------------------

const _mono = TextStyle(fontFamily: AppTheme.mono, fontSize: 12.5, color: AppTheme.bark, height: 1.45);
const _muted = TextStyle(color: AppTheme.inkSoft, fontSize: 12.5, height: 1.45);

class _Callout extends StatelessWidget {
  const _Callout({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) => Container(
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: AppTheme.sage2,
          borderRadius: BorderRadius.circular(10),
          border: Border.all(color: AppTheme.sage),
        ),
        child: Text(text, style: const TextStyle(height: 1.5)),
      );
}

class _Code extends StatelessWidget {
  const _Code({required this.text, required this.animate});

  final String text;
  final bool animate;

  @override
  Widget build(BuildContext context) => Staged(
        animate: animate,
        duration: Duration(milliseconds: math.min(2200, 300 + text.length * 6)),
        curve: Curves.linear,
        builder: (context, t) => Container(
          width: double.infinity,
          padding: const EdgeInsets.all(12),
          decoration: BoxDecoration(
            color: AppTheme.paper2,
            borderRadius: BorderRadius.circular(9),
            border: Border.all(color: AppTheme.line),
          ),
          child: SelectableText(
            text.substring(0, (text.length * t).round()) + (t < 1 ? '▌' : ''),
            style: _mono.copyWith(color: const Color(0xFF3B3F2C)),
          ),
        ),
      );
}

class _TextBox extends StatelessWidget {
  const _TextBox({required this.text, this.note});

  final String text;
  final String? note;

  @override
  Widget build(BuildContext context) => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Container(
            constraints: const BoxConstraints(maxHeight: 320),
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(
              color: AppTheme.paper2,
              borderRadius: BorderRadius.circular(9),
              border: Border.all(color: AppTheme.line),
            ),
            child: SingleChildScrollView(
              child: SelectableText(text.isEmpty ? '(no readable text)' : text,
                  style: TextStyle(
                      fontSize: 15,
                      height: 1.55,
                      color: text.isEmpty ? AppTheme.inkSoft : AppTheme.bark)),
            ),
          ),
          if (note != null) ...[const SizedBox(height: 6), Text(note!, style: _muted)],
        ],
      );
}

Uint8List? _dataUrlBytes(String? src) {
  if (src == null) return null;
  final comma = src.indexOf(',');
  if (!src.startsWith('data:') || comma < 0) return null;
  try {
    return base64Decode(src.substring(comma + 1));
  } catch (_) {
    return null;
  }
}

class _DataImage extends StatelessWidget {
  const _DataImage({required this.src, this.caption, this.maxHeight = 380});

  final String? src;
  final String? caption;
  final double maxHeight;

  @override
  Widget build(BuildContext context) {
    final bytes = _dataUrlBytes(src);
    if (bytes == null) return const Text('No preview.', style: _muted);
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      ClipRRect(
        borderRadius: BorderRadius.circular(9),
        child: ConstrainedBox(
          constraints: BoxConstraints(maxHeight: maxHeight),
          child: Image.memory(bytes, fit: BoxFit.contain, gaplessPlayback: true),
        ),
      ),
      if (caption != null) ...[const SizedBox(height: 6), Text(caption!, style: _muted)],
    ]);
  }
}

class _Kv extends StatelessWidget {
  const _Kv({required this.rows, required this.animate});

  final List rows;
  final bool animate;

  @override
  Widget build(BuildContext context) => Column(children: [
        for (final (i, row) in rows.indexed)
          Reveal(
            animate: animate,
            delay: Duration(milliseconds: 90 * i),
            child: Container(
              padding: const EdgeInsets.symmetric(vertical: 8),
              decoration: BoxDecoration(
                border: i == 0 ? null : const Border(top: BorderSide(color: AppTheme.line)),
              ),
              child: LayoutBuilder(builder: (context, c) {
                final r = row as List;
                final key = Text('${r[0]}',
                    style: const TextStyle(color: AppTheme.inkSoft, fontSize: 13));
                final value = SelectableText('${r.length > 1 ? r[1] : ''}', style: _mono);
                final why = r.length > 2 && '${r[2]}'.isNotEmpty
                    ? Text('${r[2]}', style: _muted.copyWith(fontSize: 12))
                    : null;
                if (c.maxWidth < 520) {
                  return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    key,
                    value,
                    if (why != null) why,
                  ]);
                }
                return Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  SizedBox(width: 150, child: key),
                  Expanded(flex: 3, child: value),
                  if (why != null) ...[const SizedBox(width: 12), Expanded(flex: 2, child: why)],
                ]);
              }),
            ),
          ),
      ]);
}

/// Pass / fail list. With [expectFail] (tamper test) a failed check means the
/// attack was caught.
class ChecksList extends StatelessWidget {
  const ChecksList({super.key, required this.checks, this.expectFail = false, this.animate = true});

  final List<Map<String, dynamic>> checks;
  final bool expectFail;
  final bool animate;

  @override
  Widget build(BuildContext context) => Column(children: [
        for (final (i, c) in checks.indexed)
          Staged(
            animate: animate,
            delay: Duration(milliseconds: 260 * i),
            duration: const Duration(milliseconds: 420),
            builder: (context, t) {
              final ok = c['ok'] == true;
              final na = c['ok'] == null;
              final (word, bg, fg, icon) = expectFail
                  ? (ok
                      ? ('missed it', Pal.amberSoft, Pal.amberInk, Icons.visibility_off_outlined)
                      : ('caught', AppTheme.leather, Pal.cream, Icons.shield_outlined))
                  : na
                      ? ('n/a', AppTheme.offSoft, AppTheme.off, Icons.remove)
                      : ok
                          ? ('pass', AppTheme.okSoft, AppTheme.ok, Icons.check_rounded)
                          : ('fail', Pal.brickSoft, AppTheme.brick, Icons.close_rounded);
              return Opacity(
                opacity: .25 + .75 * t,
                child: Container(
                  padding: const EdgeInsets.symmetric(vertical: 7),
                  decoration: BoxDecoration(
                    border: i == 0 ? null : const Border(top: BorderSide(color: AppTheme.line)),
                  ),
                  child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Transform.scale(
                      scale: t < 1 ? .7 + .3 * t : 1,
                      child: Container(
                        width: 96,
                        padding: const EdgeInsets.symmetric(vertical: 3),
                        decoration: BoxDecoration(
                            color: t < .5 ? AppTheme.paper2 : bg,
                            borderRadius: BorderRadius.circular(99)),
                        child: Row(mainAxisAlignment: MainAxisAlignment.center, children: [
                          if (t >= .5) Icon(icon, size: 13, color: fg),
                          const SizedBox(width: 4),
                          Text(t < .5 ? 'checking' : word,
                              style: TextStyle(
                                  fontSize: 11.5,
                                  fontWeight: FontWeight.w700,
                                  color: t < .5 ? AppTheme.inkSoft : fg)),
                        ]),
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(child: Text('${c['label']}', style: const TextStyle(height: 1.45))),
                  ]),
                ),
              );
            },
          ),
      ]);
}

class _HexDump extends StatelessWidget {
  const _HexDump({required this.d, required this.animate});

  final Map<String, dynamic> d;
  final bool animate;

  @override
  Widget build(BuildContext context) {
    final hex = '${d['hex'] ?? ''}';
    final ascii = '${d['ascii'] ?? ''}';
    final bytes = [for (var i = 0; i + 1 < hex.length; i += 2) hex.substring(i, i + 2)];
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Staged(
        animate: animate,
        duration: const Duration(milliseconds: 1400),
        curve: Curves.linear,
        builder: (context, t) {
          final shown = (bytes.length * t).round();
          return Container(
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(color: Pal.bark2, borderRadius: BorderRadius.circular(9)),
            child: SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                for (var i = 0; i < bytes.length; i += 16)
                  Text.rich(
                    TextSpan(children: [
                      TextSpan(
                          text: '${i.toRadixString(16).padLeft(4, '0')}   ',
                          style: const TextStyle(color: AppTheme.chestnut)),
                      for (var k = i; k < math.min(i + 16, bytes.length); k++)
                        TextSpan(
                          text: '${bytes[k]} ',
                          style: TextStyle(
                            color: k >= shown
                                ? Colors.transparent
                                : (i == 0 && k < 8 ? const Color(0xFFD9C47E) : Pal.termText),
                            fontWeight: i == 0 && k < 8 ? FontWeight.w700 : FontWeight.w400,
                          ),
                        ),
                      TextSpan(
                          text: '  ${ascii.substring(math.min(i, ascii.length), math.min(i + 16, ascii.length))}',
                          style: TextStyle(color: shown > i ? Pal.termDim : Colors.transparent)),
                    ]),
                    style: _mono.copyWith(color: Pal.termText, fontSize: 13),
                  ),
              ]),
            ),
          );
        },
      ),
      const SizedBox(height: 8),
      Row(children: [
        const Icon(Icons.search, size: 16, color: AppTheme.oliveDeep),
        const SizedBox(width: 6),
        Expanded(child: Text('Recognised: ${d['signature']}',
            style: const TextStyle(fontWeight: FontWeight.w600, color: AppTheme.oliveDeep))),
      ]),
    ]);
  }
}

const _shades = [
  Color(0xFFE1E8D3), Color(0xFFC9D1AE), Color(0xFFAEB48C), Color(0xFF8E9A63),
  Color(0xFF6E7B4B), Color(0xFF586B3D), Color(0xFF4A5333), Color(0xFF2A2E1F),
];

class _HashView extends StatelessWidget {
  const _HashView({required this.d, required this.animate});

  final Map<String, dynamic> d;
  final bool animate;

  @override
  Widget build(BuildContext context) {
    final hex = '${d['hex'] ?? ''}';
    final groups = [for (var i = 0; i + 8 <= hex.length; i += 8) hex.substring(i, i + 8)];
    final bytes = [for (var i = 0; i + 1 < hex.length; i += 2) int.parse(hex.substring(i, i + 2), radix: 16)];
    return Staged(
      animate: animate,
      duration: const Duration(milliseconds: 1800),
      curve: Curves.linear,
      builder: (context, t) {
        final shown = (hex.length * t).round();
        return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Wrap(spacing: 12, runSpacing: 4, children: [
            for (final (i, g) in groups.indexed)
              Text(
                String.fromCharCodes([
                  for (var k = 0; k < 8; k++)
                    i * 8 + k < shown
                        ? g.codeUnitAt(k)
                        : '0123456789abcdef'.codeUnitAt((i * 8 + k + (t * 997).round()) % 16),
                ]),
                style: TextStyle(
                  fontFamily: AppTheme.mono,
                  fontSize: 21,
                  letterSpacing: 1,
                  fontWeight: i == 0 ? FontWeight.w700 : FontWeight.w500,
                  color: i * 8 >= shown
                      ? AppTheme.oliveSoft
                      : (i == 0 ? AppTheme.leather : AppTheme.bark),
                ),
              ),
          ]),
          const SizedBox(height: 12),
          SizedBox(
            height: 24,
            child: Row(children: [
              for (final (i, b) in bytes.indexed)
                Expanded(
                  child: Container(
                    margin: const EdgeInsets.symmetric(horizontal: 1),
                    decoration: BoxDecoration(
                      color: i * 2 < shown ? _shades[b >> 5] : AppTheme.paper2,
                      borderRadius: BorderRadius.circular(2),
                    ),
                  ),
                ),
            ]),
          ),
          const SizedBox(height: 8),
          Text('${d['note'] ?? ''}. Each square is one byte of the hash, shaded by value; the first '
              'eight characters are the short name the rest of this screen uses.', style: _muted),
        ]);
      },
    );
  }
}

class _Compare extends StatelessWidget {
  const _Compare({required this.d, required this.animate});

  final Map<String, dynamic> d;
  final bool animate;

  @override
  Widget build(BuildContext context) {
    final a = '${d['a'] ?? ''}', b = '${d['b'] ?? ''}';
    var diff = 0;
    for (var i = 0; i < b.length && i < a.length; i++) {
      if (a[i] != b[i]) diff++;
    }
    return Staged(
      animate: animate,
      duration: const Duration(milliseconds: 1600),
      curve: Curves.linear,
      builder: (context, t) {
        final shown = (b.length * t).round();
        return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('${d['a_label']}', style: _muted),
          SelectableText(a, style: _mono.copyWith(fontSize: 14)),
          const SizedBox(height: 10),
          Text('${d['b_label']}', style: _muted),
          Text.rich(
            TextSpan(children: [
              for (var i = 0; i < b.length; i++)
                TextSpan(
                  text: b[i],
                  style: i >= shown
                      ? const TextStyle(color: Colors.transparent)
                      : (i < a.length && a[i] == b[i])
                          ? null
                          : const TextStyle(
                              color: AppTheme.brick,
                              backgroundColor: Pal.brickSoft,
                              fontWeight: FontWeight.w700),
                ),
            ]),
            style: _mono.copyWith(fontSize: 14),
          ),
          const SizedBox(height: 12),
          Row(children: [
            Pill('${d['note']}', bg: Pal.brickSoft, fg: AppTheme.brick, icon: Icons.bolt),
            const SizedBox(width: 8),
            Flexible(
              child: Text('$diff of ${b.length} hex characters differ. One bit in, an unrelated '
                  'fingerprint out, so any edit to the file is visible.', style: _muted),
            ),
          ]),
        ]);
      },
    );
  }
}

class _Blob extends StatelessWidget {
  const _Blob({required this.d, required this.animate});

  final Map<String, dynamic> d;
  final bool animate;

  @override
  Widget build(BuildContext context) {
    final total = (d['total'] as num?)?.toDouble() ?? 1;
    final ct = (d['ciphertext_bytes'] as num?)?.toInt() ?? 0;
    double w(num n) => math.max(.06, n / total);
    final segments = [
      ('v${d['version']}', w(1), AppTheme.bark),
      ('nonce 12 B', math.max(.14, w(12)), AppTheme.olive),
      ('ciphertext ${_thousands(ct)} B', 0.0, AppTheme.leather),
      ('GCM tag 16 B', math.max(.12, w(16)), AppTheme.brick),
    ];
    final fixed = segments.fold<double>(0, (s, e) => s + e.$2);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Staged(
        animate: animate,
        duration: const Duration(milliseconds: 1300),
        builder: (context, t) => ClipRRect(
          borderRadius: BorderRadius.circular(8),
          child: SizedBox(
            height: 40,
            child: LayoutBuilder(builder: (context, c) {
              final width = c.maxWidth;
              return Row(children: [
                for (final (i, s) in segments.indexed)
                  AnimatedContainer(
                    duration: Duration.zero,
                    width: width *
                        (s.$2 == 0 ? (1 - fixed).clamp(.2, 1.0) : s.$2) *
                        ((t * 4 - i).clamp(0.0, 1.0)),
                    color: s.$3,
                    alignment: Alignment.center,
                    child: Text(s.$1,
                        maxLines: 1,
                        overflow: TextOverflow.clip,
                        style: const TextStyle(color: Pal.cream, fontSize: 11.5)),
                  ),
              ]);
            }),
          ),
        ),
      ),
      const SizedBox(height: 12),
      Row(crossAxisAlignment: CrossAxisAlignment.center, children: [
        Expanded(child: _bytesBox('first 16 bytes, plaintext', '${d['plain_head']}', AppTheme.sage2)),
        const Padding(
          padding: EdgeInsets.symmetric(horizontal: 8),
          child: Column(children: [
            Icon(Icons.lock, color: AppTheme.leather),
            Text('AES-GCM', style: TextStyle(fontSize: 10.5, color: AppTheme.inkSoft)),
          ]),
        ),
        Expanded(child: _bytesBox('first 16 bytes, as stored', '${d['cipher_head']}', Pal.amberSoft)),
      ]),
      const SizedBox(height: 10),
      _Kv(animate: animate, rows: [
        ['nonce', d['nonce'], 'fresh for every object'],
        ['tag', d['tag'], 'detects any change to the stored bytes'],
        ['bound to (AAD)', d['aad'], 'a blob cannot be moved to another item'],
        ['address', d['cid'], 'content address of the ciphertext'],
        if (d['pinned'] != null) ['pinned', d['pinned'] == true ? 'yes' : 'no', ''],
      ]),
    ]);
  }

  Widget _bytesBox(String label, String hex, Color bg) => Container(
        padding: const EdgeInsets.all(10),
        decoration: BoxDecoration(color: bg, borderRadius: BorderRadius.circular(9)),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(label, style: _muted.copyWith(fontSize: 11.5)),
          const SizedBox(height: 3),
          Text(_spaced(hex), style: _mono.copyWith(fontSize: 12)),
        ]),
      );
}

String _spaced(String hex) =>
    [for (var i = 0; i + 1 < hex.length; i += 2) hex.substring(i, i + 2)].join(' ');

String _thousands(int n) => n.toString().replaceAllMapped(RegExp(r'\B(?=(\d{3})+(?!\d))'), (_) => ',');

/// Custody events as linked cards: each entry hash feeds the next one's prev.
class EventsChain extends StatelessWidget {
  const EventsChain({super.key, required this.events, this.formula, this.animate = true});

  final List<Map<String, dynamic>> events;
  final String? formula;
  final bool animate;

  @override
  Widget build(BuildContext context) => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (formula != null) ...[
            _Code(text: formula!, animate: false),
            const SizedBox(height: 12),
          ],
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Row(crossAxisAlignment: CrossAxisAlignment.center, children: [
              for (final (i, e) in events.indexed) ...[
                if (i > 0)
                  Staged(
                    animate: animate,
                    delay: Duration(milliseconds: 320 * i),
                    duration: const Duration(milliseconds: 380),
                    builder: (context, t) => SizedBox(
                      width: 46,
                      child: Opacity(
                        opacity: t,
                        child: const Column(children: [
                          Icon(Icons.arrow_forward, color: AppTheme.chestnut, size: 20),
                          Text('prev', style: TextStyle(fontSize: 10, color: AppTheme.inkSoft)),
                        ]),
                      ),
                    ),
                  ),
                Reveal(
                  animate: animate,
                  delay: Duration(milliseconds: 320 * i),
                  child: _EventCard(e: e),
                ),
              ],
            ]),
          ),
        ],
      );
}

class _EventCard extends StatelessWidget {
  const _EventCard({required this.e});

  final Map<String, dynamic> e;

  @override
  Widget build(BuildContext context) {
    final ts = e['timestamp_ms'] is num
        ? DateTime.fromMillisecondsSinceEpoch((e['timestamp_ms'] as num).toInt(), isUtc: true)
            .toIso8601String()
            .substring(11, 23)
        : '';
    Widget row(String k, String? v, {bool bold = false}) => Padding(
          padding: const EdgeInsets.only(top: 2),
          child: Row(children: [
            SizedBox(width: 48, child: Text(k, style: _muted.copyWith(fontSize: 11.5))),
            Text(shortH(v, 8),
                style: _mono.copyWith(
                    fontSize: 11.5, fontWeight: bold ? FontWeight.w700 : FontWeight.w400)),
          ]),
        );
    return Container(
      width: 236,
      padding: const EdgeInsets.all(11),
      decoration: BoxDecoration(
        color: AppTheme.paper2,
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: AppTheme.line),
      ),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 1),
            decoration:
                BoxDecoration(color: AppTheme.leather, borderRadius: BorderRadius.circular(5)),
            child: Text('${e['stage']}',
                style: const TextStyle(color: Pal.cream, fontSize: 12, fontWeight: FontWeight.w600)),
          ),
          const Spacer(),
          Text('#${e['case_seq']}', style: _muted),
        ]),
        if (e['subject'] != null)
          Padding(
            padding: const EdgeInsets.only(top: 3),
            child: Text('${e['subject']}', style: _muted.copyWith(fontSize: 11.5)),
          ),
        const SizedBox(height: 4),
        row('output', e['output_hash'] as String?),
        row('prev', e['prev_entry_hash'] as String?),
        row('entry', e['entry_hash'] as String?, bold: true),
        if (ts.isNotEmpty) row('time', ts),
      ]),
    );
  }
}

class _PHash extends StatelessWidget {
  const _PHash({required this.d, required this.animate});

  final Map<String, dynamic> d;
  final bool animate;

  @override
  Widget build(BuildContext context) {
    final hex = '${d['hex'] ?? ''}';
    final bits = [
      for (final c in hex.split('')) ...int.parse(c, radix: 16).toRadixString(2).padLeft(4, '0').split('')
    ];
    final side = math.sqrt(bits.length).ceil().clamp(1, 64);
    return Wrap(spacing: 20, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.start, children: [
      Staged(
        animate: animate,
        duration: const Duration(milliseconds: 1500),
        curve: Curves.linear,
        builder: (context, t) => SizedBox(
          width: 224,
          child: GridView.count(
            crossAxisCount: side,
            mainAxisSpacing: 2,
            crossAxisSpacing: 2,
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            children: [
              for (final (i, b) in bits.indexed)
                DecoratedBox(
                  decoration: BoxDecoration(
                    color: i / bits.length > t
                        ? AppTheme.paper2
                        : (b == '1' ? AppTheme.oliveDeep : AppTheme.sage),
                    borderRadius: BorderRadius.circular(2),
                  ),
                ),
            ],
          ),
        ),
      ),
      ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 420),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          SelectableText(hex, style: _mono),
          const SizedBox(height: 8),
          Text('${bits.length} bits built from the image\'s low-frequency structure, so resizing '
              'or recompressing changes only a few of them. Compared with ${d['compared']} other '
              'image(s) in this case; computed in ${d['ms']} ms.', style: _muted),
        ]),
      ),
    ]);
  }
}

class _Similar extends StatelessWidget {
  const _Similar({required this.d});

  final Map<String, dynamic> d;

  @override
  Widget build(BuildContext context) {
    final matches = (d['matches'] as List?) ?? const [];
    if (matches.isEmpty) {
      return _Callout(text: 'No other image in this case looks similar (${d['compared']} compared).');
    }
    return Column(children: [
      for (final m in matches)
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 6),
          child: Builder(builder: (context) {
            final mm = m as Map;
            final frac = (mm['distance_fraction'] as num?)?.toDouble() ?? 0;
            final near = mm['verdict'] == 'near_duplicate';
            return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Row(children: [
                Pill('${mm['verdict']}'.replaceAll('_', ' '),
                    bg: near ? AppTheme.leather : Pal.amberSoft, fg: near ? Pal.cream : Pal.amberInk),
                const SizedBox(width: 8),
                Expanded(
                  child: Text('${mm['distance']} of 256 bits differ '
                      '(${(frac * 100).toStringAsFixed(1)}%), item ${shortH('${mm['evidence_id']}', 8)}'),
                ),
              ]),
              const SizedBox(height: 5),
              ClipRRect(
                borderRadius: BorderRadius.circular(99),
                child: LinearProgressIndicator(
                  value: 1 - frac,
                  minHeight: 7,
                  backgroundColor: AppTheme.sage2,
                  color: near ? AppTheme.leather : Pal.amber,
                ),
              ),
            ]);
          }),
        ),
    ]);
  }
}

class _Ela extends StatelessWidget {
  const _Ela({required this.d, required this.animate});

  final Map<String, dynamic> d;
  final bool animate;

  @override
  Widget build(BuildContext context) {
    final m = Map<String, dynamic>.from((d['metrics'] as Map?) ?? const {});
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      if (d['src'] != null)
        Staged(
          animate: animate,
          duration: const Duration(milliseconds: 1600),
          builder: (context, t) => ClipRect(
            child: Align(
              alignment: Alignment.centerLeft,
              widthFactor: 1,
              child: ShaderMask(
                shaderCallback: (r) => LinearGradient(
                  colors: const [Colors.white, Colors.white, Colors.transparent],
                  stops: [0, t, math.min(1, t + .05)],
                ).createShader(r),
                blendMode: BlendMode.dstIn,
                child: _DataImage(src: d['src'] as String?, maxHeight: 420),
              ),
            ),
          ),
        ),
      const SizedBox(height: 10),
      Wrap(spacing: 10, runSpacing: 10, children: [
        for (final k in ['mean_error', 'p99_error', 'max_error'])
          _Stat(value: '${m[k] ?? '—'}', label: k.replaceAll('_', ' ')),
      ]),
      if (m['note'] != null) ...[const SizedBox(height: 8), Text('${m['note']}', style: _muted)],
    ]);
  }
}

class _Stat extends StatelessWidget {
  const _Stat({required this.value, required this.label});

  final String value;
  final String label;

  @override
  Widget build(BuildContext context) => Container(
        constraints: const BoxConstraints(minWidth: 120),
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 9),
        decoration: BoxDecoration(
          color: AppTheme.paper2,
          borderRadius: BorderRadius.circular(9),
          border: Border.all(color: AppTheme.line),
        ),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(value,
              style: const TextStyle(fontFamily: Pal.serif, fontSize: 21, fontWeight: FontWeight.w600)),
          Text(label, style: _muted.copyWith(fontSize: 11.5)),
        ]),
      );
}

class _Scores extends StatelessWidget {
  const _Scores({required this.d, required this.animate});

  final Map<String, dynamic> d;
  final bool animate;

  @override
  Widget build(BuildContext context) {
    final scores = ((d['scores'] as Map?) ?? const {}).entries.toList()
      ..sort((a, b) => (b.value as num).compareTo(a.value as num));
    final label = d['label'];
    final thr = (d['threshold'] as num?)?.toDouble() ?? 0;
    final conf = (d['confidence'] as num?)?.toDouble() ?? 0;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Staged(
        animate: animate,
        duration: const Duration(milliseconds: 1300),
        builder: (context, t) => Column(children: [
          for (final e in scores)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 5),
              child: Row(children: [
                SizedBox(
                  width: 120,
                  child: Text('${e.key}'.replaceAll('_', ' '),
                      style: TextStyle(
                          fontWeight: e.key == label ? FontWeight.w700 : FontWeight.w400)),
                ),
                Expanded(
                  child: LayoutBuilder(builder: (context, c) {
                    final v = (e.value as num).toDouble();
                    return SizedBox(
                      height: 16,
                      child: Stack(clipBehavior: Clip.none, children: [
                        Container(
                            decoration: BoxDecoration(
                                color: AppTheme.sage2, borderRadius: BorderRadius.circular(99))),
                        Container(
                          width: c.maxWidth * v * t,
                          decoration: BoxDecoration(
                            color: e.key == label ? AppTheme.leather : AppTheme.oliveSoft,
                            borderRadius: BorderRadius.circular(99),
                          ),
                        ),
                        if (e.key == label)
                          Positioned(
                            left: c.maxWidth * thr - 1,
                            top: -4,
                            bottom: -4,
                            child: Tooltip(
                              message: 'low-confidence threshold $thr',
                              child: Container(width: 2.5, color: AppTheme.brick),
                            ),
                          ),
                      ]),
                    );
                  }),
                ),
                SizedBox(
                  width: 56,
                  child: Text(((e.value as num) * t).toStringAsFixed(2),
                      textAlign: TextAlign.right, style: _mono),
                ),
              ]),
            ),
        ]),
      ),
      const SizedBox(height: 12),
      Wrap(spacing: 8, runSpacing: 8, children: [
        Chip2(Text.rich(TextSpan(children: [
          const TextSpan(text: 'classified as '),
          TextSpan(text: '$label', style: const TextStyle(fontWeight: FontWeight.w700)),
        ]))),
        Chip2(Text('confidence ${conf.toStringAsFixed(2)}')),
        Chip2(Text(d['low'] == true ? 'low confidence: needs human review' : 'above the $thr threshold')),
        Chip2(Text('language ${d['language']}')),
        Chip2(Text('${d['model']}')),
        Chip2(Text('${d['ms']} ms')),
      ]),
    ]);
  }
}

class _Severity extends StatelessWidget {
  const _Severity({required this.d, required this.animate});

  final Map<String, dynamic> d;
  final bool animate;

  static const levels = ['Low', 'Medium', 'High', 'Critical'];

  @override
  Widget build(BuildContext context) {
    final level = d['level'] as String?;
    final idx = levels.indexOf(level ?? '');
    final rationale = (d['rationale'] as List?) ?? const [];
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Wrap(spacing: 18, runSpacing: 10, crossAxisAlignment: WrapCrossAlignment.center, children: [
        Text(level ?? 'none',
            style: const TextStyle(
                fontFamily: Pal.serif, fontSize: 38, fontWeight: FontWeight.w600, color: AppTheme.brick)),
        Chip2(Text('${d['status']}')),
        if (d['provisional'] == true)
          Chip2(Text('provisional${d['possible_level'] != null ? ', could become ${d['possible_level']}' : ''}')),
      ]),
      const SizedBox(height: 10),
      Staged(
        animate: animate,
        duration: const Duration(milliseconds: 1200),
        builder: (context, t) => Row(children: [
          for (final (i, l) in levels.indexed)
            Expanded(
              child: Column(children: [
                Container(
                  height: 12,
                  margin: const EdgeInsets.symmetric(horizontal: 2),
                  decoration: BoxDecoration(
                    color: i <= idx && t * (idx + 1) > i
                        ? Color.lerp(AppTheme.oliveSoft, AppTheme.brick, i / 3)
                        : AppTheme.paper2,
                    borderRadius: BorderRadius.circular(99),
                    border: Border.all(color: AppTheme.line),
                  ),
                ),
                const SizedBox(height: 4),
                Text(l,
                    style: TextStyle(
                        fontSize: 11.5,
                        fontWeight: i == idx ? FontWeight.w700 : FontWeight.w400,
                        color: i == idx ? AppTheme.brick : AppTheme.inkSoft)),
              ]),
            ),
        ]),
      ),
      if (rationale.isNotEmpty) ...[
        const SizedBox(height: 12),
        const Text('Why', style: TextStyle(fontWeight: FontWeight.w700)),
        for (final r in rationale)
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              const Text('•  ', style: TextStyle(color: AppTheme.leather)),
              Expanded(child: Text(r is String ? r : jsonEncode(r))),
            ]),
          ),
      ],
    ]);
  }
}

class _Tree extends StatelessWidget {
  const _Tree({required this.d, required this.animate});

  final Map<String, dynamic> d;
  final bool animate;

  @override
  Widget build(BuildContext context) {
    final levels = [
      for (final l in (d['levels'] as List? ?? const []))
        [for (final n in l as List) Map<String, dynamic>.from(n as Map)]
    ];
    final events = [for (final e in (d['events'] as List? ?? const [])) Map<String, dynamic>.from(e as Map)];
    final proof = (d['proof'] as List?) ?? const [];
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      MerkleTreeView(
        levels: levels,
        events: events,
        proofLeaf: (d['proof_leaf'] as num?)?.toInt() ?? -1,
        animate: animate,
      ),
      const SizedBox(height: 12),
      Row(children: [
        const Text('Root  ', style: TextStyle(fontWeight: FontWeight.w700)),
        Expanded(child: SelectableText('${d['root']}', style: _mono)),
      ]),
      if (d['explorer'] != true) ...[
        const SizedBox(height: 8),
        ChecksList(animate: animate, checks: [
          {
            'ok': d['proof_ok'] == true,
            'label': 'The ${proof.length} sibling hashes alone rebuild this root from leaf '
                '${d['proof_leaf']}: that is all a verifier needs to check one item.',
          }
        ]),
      ],
    ]);
  }
}

class RootsList extends StatelessWidget {
  const RootsList({super.key, required this.roots});

  final List<Map<String, dynamic>> roots;

  @override
  Widget build(BuildContext context) {
    if (roots.isEmpty) return const Text('No roots yet.', style: _muted);
    return Column(children: [
      for (final (i, r) in roots.indexed)
        IntrinsicHeight(
          child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            SizedBox(
              width: 28,
              child: Column(children: [
                Container(
                  width: 14,
                  height: 14,
                  margin: const EdgeInsets.only(top: 10),
                  decoration: BoxDecoration(
                    color: r['tx_hash'] != null || r['block_number'] != null
                        ? AppTheme.leather
                        : AppTheme.paper,
                    shape: BoxShape.circle,
                    border: Border.all(color: AppTheme.leather, width: 2),
                  ),
                ),
                if (i < roots.length - 1)
                  Expanded(child: Container(width: 2, color: AppTheme.oliveSoft)),
              ]),
            ),
            Expanded(
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 6),
                child: Wrap(spacing: 10, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
                  Text('#${r['index']}', style: const TextStyle(fontWeight: FontWeight.w700)),
                  Text(shortH('${r['root']}', 12), style: _mono),
                  Chip2(Text('${r['event_count']} events')),
                  r['block_number'] != null
                      ? Pill('anchored, block ${r['block_number']}', bg: AppTheme.okSoft, fg: AppTheme.ok)
                      : const Pill('not anchored yet', bg: Pal.amberSoft, fg: Pal.amberInk),
                ]),
              ),
            ),
          ]),
        ),
    ]);
  }
}

class _Tx extends StatelessWidget {
  const _Tx({required this.d, required this.animate});

  final Map<String, dynamic> d;
  final bool animate;

  @override
  Widget build(BuildContext context) {
    final ev = d['event'] as Map?;
    return Wrap(spacing: 18, runSpacing: 14, crossAxisAlignment: WrapCrossAlignment.start, children: [
      Staged(
        animate: animate,
        duration: const Duration(milliseconds: 1100),
        curve: Curves.easeOutBack,
        builder: (context, t) => Transform.translate(
          offset: Offset(0, (1 - t) * -24),
          child: Opacity(
            opacity: t.clamp(0, 1),
            child: Container(
              width: 170,
              padding: const EdgeInsets.all(14),
              decoration: BoxDecoration(
                color: AppTheme.bark,
                borderRadius: BorderRadius.circular(12),
                boxShadow: const [BoxShadow(color: Color(0x332A2E1F), blurRadius: 12, offset: Offset(0, 6))],
              ),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                const Row(children: [
                  Icon(Icons.view_in_ar_outlined, color: Pal.cream, size: 18),
                  SizedBox(width: 6),
                  Text('block', style: TextStyle(color: AppTheme.oliveSoft, fontSize: 12)),
                ]),
                Text('#${d['block']}',
                    style: const TextStyle(
                        color: Pal.cream, fontFamily: Pal.serif, fontSize: 26, fontWeight: FontWeight.w600)),
                const SizedBox(height: 6),
                Container(
                  padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 3),
                  decoration: BoxDecoration(color: AppTheme.leather, borderRadius: BorderRadius.circular(5)),
                  child: Text('tx ${shortH('${d['tx_hash']}', 6)}',
                      style: const TextStyle(color: Pal.cream, fontFamily: AppTheme.mono, fontSize: 11)),
                ),
              ]),
            ),
          ),
        ),
      ),
      ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 640),
        child: _Kv(animate: animate, rows: [
          if (d['call'] != null) ['call', d['call'], ''],
          ['tx hash', d['tx_hash'], ''],
          ['block', d['block'], ''],
          if (d['gas_used'] != null) ['gas used', _thousands((d['gas_used'] as num).toInt()), ''],
          if (d['sender'] != null) ['from', d['sender'], 'allow-listed anchoring account'],
          if (d['to'] != null) ['to', '${d['to']} (EvidenceRegistry)', ''],
          if (d['status'] != null) ['status', d['status'] == 1 ? 'success' : 'reverted', ''],
          if (ev != null)
            ['event', 'RootAnchored(${ev.entries.map((e) => '${e.key}=${shortH('${e.value}', 8)}').join(', ')})', ''],
        ]),
      ),
    ]);
  }
}

class _Disclosure extends StatelessWidget {
  const _Disclosure({required this.d, required this.animate});

  final Map<String, dynamic> d;
  final bool animate;

  @override
  Widget build(BuildContext context) {
    final lens = ((d['proof_lengths'] as List?) ?? const []).join(', ');
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text('What the victim hands over to prove this one item: its ${d['events']} custody events, '
          'a proof for each ($lens hashes), the case salt, the commitment and the root. Nothing '
          'about the case\'s other items.', style: const TextStyle(height: 1.5)),
      const SizedBox(height: 10),
      Wrap(spacing: 8, runSpacing: 8, children: [
        for (final p in ['custody events', 'Merkle proofs', 'case salt', 'commitment', 'root'])
          Chip2(Row(mainAxisSize: MainAxisSize.min, children: [
            const Icon(Icons.inventory_2_outlined, size: 13, color: AppTheme.oliveDeep),
            const SizedBox(width: 4),
            Text(p),
          ])),
      ]),
      const SizedBox(height: 10),
      ChecksList(animate: animate, checks: [
        {'ok': d['consistent'] == true, 'label': 'Chain and proofs rebuild the root ${shortH('${d['root']}')}'},
        {'ok': d['anchored'], 'label': 'That root is anchored on the chain for this commitment'},
        {'ok': d['file_matches'] == true, 'label': 'The file itself matches the INGEST hash'},
      ]),
    ]);
  }
}

class _Prompt extends StatefulWidget {
  const _Prompt({required this.d});

  final Map<String, dynamic> d;

  @override
  State<_Prompt> createState() => _PromptState();
}

class _PromptState extends State<_Prompt> {
  bool _system = false;

  @override
  Widget build(BuildContext context) {
    final text = '${widget.d['text'] ?? ''}';
    final spans = <TextSpan>[];
    final re = RegExp(r'<<<(BEGIN|END) EVIDENCE>>>|\[(phone number|CNIC|e-mail)\]');
    var last = 0;
    for (final m in re.allMatches(text)) {
      spans.add(TextSpan(text: text.substring(last, m.start)));
      final fence = m.group(1) != null;
      spans.add(TextSpan(
        text: m.group(0),
        style: fence
            ? const TextStyle(color: AppTheme.brick, fontFamily: AppTheme.mono, fontSize: 12.5,
                fontWeight: FontWeight.w700)
            : const TextStyle(backgroundColor: Pal.amberSoft, color: Pal.amberInk,
                fontWeight: FontWeight.w700),
      ));
      last = m.end;
    }
    spans.add(TextSpan(text: text.substring(last)));
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      InkWell(
        onTap: () => setState(() => _system = !_system),
        child: Row(children: [
          Icon(_system ? Icons.expand_less : Icons.expand_more, size: 18, color: AppTheme.inkSoft),
          const Text('System prompt (fixed, versioned)', style: _muted),
        ]),
      ),
      if (_system) ...[
        const SizedBox(height: 6),
        _Code(text: '${widget.d['system'] ?? ''}', animate: false),
      ],
      const SizedBox(height: 8),
      Container(
        constraints: const BoxConstraints(maxHeight: 340),
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: AppTheme.paper2,
          borderRadius: BorderRadius.circular(9),
          border: Border.all(color: AppTheme.line),
        ),
        child: SingleChildScrollView(
          child: SelectableText.rich(TextSpan(children: spans),
              style: const TextStyle(fontSize: 14, height: 1.55, color: AppTheme.bark)),
        ),
      ),
      const SizedBox(height: 8),
      const Wrap(spacing: 14, runSpacing: 6, children: [
        _Mark(bg: Colors.transparent, fg: AppTheme.brick, label: '<<<BEGIN EVIDENCE>>>',
            text: 'fence around untrusted OCR text'),
        _Mark(bg: Pal.amberSoft, fg: Pal.amberInk, label: '[phone number]',
            text: 'identifier masked by code'),
      ]),
      const SizedBox(height: 6),
      const Text('Every line outside the fenced block is written by code from stored results. Phone '
          'numbers, CNICs and e-mails were masked before the model sees anything.', style: _muted),
    ]);
  }
}

class _Mark extends StatelessWidget {
  const _Mark({required this.bg, required this.fg, required this.label, required this.text});

  final Color bg;
  final Color fg;
  final String label;
  final String text;

  @override
  Widget build(BuildContext context) => Row(mainAxisSize: MainAxisSize.min, children: [
        Container(
          color: bg,
          padding: const EdgeInsets.symmetric(horizontal: 3),
          child: Text(label,
              style: TextStyle(color: fg, fontFamily: AppTheme.mono, fontSize: 11.5,
                  fontWeight: FontWeight.w700)),
        ),
        const SizedBox(width: 6),
        Text(text, style: _muted.copyWith(fontSize: 12)),
      ]);
}

class _Slm extends StatelessWidget {
  const _Slm({required this.d, required this.animate});

  final Map<String, dynamic> d;
  final bool animate;

  double _n(String k) => (d[k] as num?)?.toDouble() ?? 0;

  @override
  Widget build(BuildContext context) {
    final raw = '${d['raw'] ?? ''}';
    final load = _n('load_s'), prompt = _n('prompt_s'), out = _n('output_s');
    final total = math.max(_n('total_s'), load + prompt + out);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Staged(
        animate: animate,
        duration: Duration(milliseconds: math.min(4000, 400 + raw.length * 4)),
        curve: Curves.linear,
        builder: (context, t) => Container(
          constraints: const BoxConstraints(maxHeight: 300),
          padding: const EdgeInsets.all(12),
          decoration: BoxDecoration(color: Pal.bark2, borderRadius: BorderRadius.circular(9)),
          child: SingleChildScrollView(
            reverse: t < 1,
            child: SelectableText(
              raw.substring(0, (raw.length * t).round()) + (t < 1 ? '▌' : ''),
              style: _mono.copyWith(color: Pal.termText, fontSize: 13),
            ),
          ),
        ),
      ),
      const SizedBox(height: 12),
      const Text('Where the time went', style: TextStyle(fontWeight: FontWeight.w600)),
      const SizedBox(height: 6),
      if (total > 0)
        ClipRRect(
          borderRadius: BorderRadius.circular(7),
          child: SizedBox(
            height: 26,
            child: Row(children: [
              for (final (v, label, c) in [
                (load, 'load', AppTheme.oliveSoft),
                (prompt, 'read input', AppTheme.olive),
                (out, 'write answer', AppTheme.leather),
              ])
                if (v > 0)
                  Expanded(
                    flex: math.max(1, (v / total * 1000).round()),
                    child: Container(
                      color: c,
                      alignment: Alignment.center,
                      child: Text('$label ${v.toStringAsFixed(1)}s',
                          maxLines: 1,
                          overflow: TextOverflow.clip,
                          style: const TextStyle(color: Pal.cream, fontSize: 11)),
                    ),
                  ),
            ]),
          ),
        ),
      const SizedBox(height: 10),
      Wrap(spacing: 10, runSpacing: 10, children: [
        _Stat(value: '${d['total_s']}s', label: 'total'),
        _Stat(value: '${d['load_s']}s', label: 'model load'),
        _Stat(value: '${d['prompt_tokens']}', label: 'input tokens in ${d['prompt_s']}s'),
        _Stat(value: '${d['output_tokens']}', label: 'output tokens in ${d['output_s']}s'),
        _Stat(value: '${d['rate'] ?? '?'}', label: 'tokens per second'),
      ]),
    ]);
  }
}

class _Summary extends StatelessWidget {
  const _Summary({required this.d});

  final Map<String, dynamic> d;

  @override
  Widget build(BuildContext context) {
    final r = Map<String, dynamic>.from((d['result'] as Map?) ?? const {});
    final model = Map<String, dynamic>.from((r['model'] as Map?) ?? const {});
    final missing = (r['missing_info'] as List?) ?? const [];
    final ready = r['status'] == 'ready';
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Wrap(spacing: 8, runSpacing: 8, children: [
        Pill.status(ready ? 'done' : 'failed', label: '${r['status']}'),
        if (r['error'] != null) Chip2(Text('${r['error']}')),
        Chip2(Text('${model['name'] ?? ''} ${model['prompt_version'] ?? ''}')),
      ]),
      const SizedBox(height: 12),
      if (r['summary'] != null)
        Container(
          padding: const EdgeInsets.fromLTRB(18, 14, 18, 14),
          decoration: const BoxDecoration(
            border: Border(left: BorderSide(color: AppTheme.leather, width: 4)),
            color: AppTheme.sage2,
          ),
          child: SelectableText('${r['summary']}',
              style: const TextStyle(fontFamily: Pal.serif, fontSize: 17, height: 1.65)),
        )
      else
        const Text('No summary is shown: a failed summary is never displayed or stored.', style: _muted),
      if (missing.isNotEmpty) ...[
        const SizedBox(height: 12),
        const Text('Missing information', style: TextStyle(fontWeight: FontWeight.w700)),
        for (final m in missing)
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text('•  $m'),
          ),
      ],
      if (r['disclaimer'] != null) ...[
        const SizedBox(height: 10),
        Text('${r['disclaimer']}', style: _muted),
      ],
    ]);
  }
}
