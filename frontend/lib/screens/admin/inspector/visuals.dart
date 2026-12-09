import 'dart:async';

import 'package:flutter/material.dart';

import '../../../theme/app_theme.dart';
import 'inspector_store.dart';

/// Extra colours of the original inspector page (the rest are in AppTheme).
abstract final class Pal {
  static const cream = Color(0xFFFBF3DD);
  static const amber = Color(0xFFB08436);
  static const bark2 = Color(0xFF1F2217);
  static const termHead = Color(0xFF272A1D);
  static const termText = Color(0xFFE9E3CC);
  static const termDim = Color(0xFF6F735C);
  static const railLine = Color(0xFF3A3F2C);
  static const railText = Color(0xFFA9A58C);
  static const brickSoft = Color(0xFFF3E2DC);
  static const amberSoft = Color(0xFFF4E7C6);
  static const amberInk = Color(0xFF6B5320);
  static const serif = 'Georgia';
}

String shortH(String? h, [int n = 10]) {
  if (h == null || h.isEmpty) return '';
  return h.length > 2 * n + 1 ? '${h.substring(0, n)}…${h.substring(h.length - 4)}' : h;
}

String clock(int t) {
  final d = DateTime.fromMillisecondsSinceEpoch(t);
  String two(int v) => v.toString().padLeft(2, '0');
  return '${two(d.hour)}:${two(d.minute)}:${two(d.second)}.${d.millisecond.toString().padLeft(3, '0')}';
}

/// Runs a 0→1 animation once, after [delay]. Give it a new key to replay it.
class Staged extends StatefulWidget {
  const Staged({
    super.key,
    required this.builder,
    this.delay = Duration.zero,
    this.duration = const Duration(milliseconds: 700),
    this.curve = Curves.easeOutCubic,
    this.animate = true,
  });

  final Widget Function(BuildContext context, double t) builder;
  final Duration delay;
  final Duration duration;
  final Curve curve;

  /// When false the widget is shown finished straight away.
  final bool animate;

  @override
  State<Staged> createState() => _StagedState();
}

class _StagedState extends State<Staged> with SingleTickerProviderStateMixin {
  late final AnimationController _c =
      AnimationController(vsync: this, duration: widget.duration, value: widget.animate ? 0 : 1);
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    if (widget.animate) {
      if (widget.delay == Duration.zero) {
        _c.forward();
      } else {
        _timer = Timer(widget.delay, () {
          if (mounted) _c.forward();
        });
      }
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AnimatedBuilder(
        animation: _c,
        builder: (context, _) => widget.builder(context, widget.curve.transform(_c.value)),
      );
}

/// Fades and lifts its child in (the "reveal" of the original page).
class Reveal extends StatelessWidget {
  const Reveal({super.key, required this.child, this.delay = Duration.zero, this.animate = true});

  final Widget child;
  final Duration delay;
  final bool animate;

  @override
  Widget build(BuildContext context) => Staged(
        delay: delay,
        animate: animate,
        duration: const Duration(milliseconds: 520),
        builder: (context, t) => Opacity(
          opacity: t,
          child: Transform.translate(offset: Offset(0, (1 - t) * 10), child: child),
        ),
      );
}

class InkCard extends StatelessWidget {
  const InkCard({super.key, this.title, this.subtitle, required this.child, this.padding,
      this.color = AppTheme.paper, this.border = AppTheme.line, this.trailing});

  final String? title;
  final String? subtitle;
  final Widget child;
  final EdgeInsets? padding;
  final Color color;
  final Color border;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: padding ?? const EdgeInsets.fromLTRB(18, 16, 18, 18),
      decoration: BoxDecoration(
        color: color,
        borderRadius: BorderRadius.circular(13),
        border: Border.all(color: border),
        boxShadow: const [
          BoxShadow(color: Color(0x0F2A2E1F), blurRadius: 14, offset: Offset(0, 4)),
        ],
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          if (title != null) ...[
            Row(children: [
              Expanded(
                child: Text(title!,
                    style: const TextStyle(
                        fontFamily: Pal.serif,
                        fontSize: 17,
                        fontWeight: FontWeight.w600,
                        color: AppTheme.bark)),
              ),
              if (trailing != null) trailing!,
            ]),
            if (subtitle != null) ...[
              const SizedBox(height: 2),
              Text(subtitle!, style: const TextStyle(color: AppTheme.inkSoft, fontSize: 12.5)),
            ],
            const SizedBox(height: 12),
          ],
          child,
        ],
      ),
    );
  }
}

class Pill extends StatelessWidget {
  const Pill(this.label, {super.key, this.bg = AppTheme.sage, this.fg = AppTheme.oliveDeep,
      this.icon});

  final String label;
  final Color bg;
  final Color fg;
  final IconData? icon;

  static Pill status(String status, {String? label}) {
    final (bg, fg) = switch (status) {
      'paused' || 'next' => (Pal.amberSoft, Pal.amberInk),
      'failed' || 'stopped' => (Pal.brickSoft, AppTheme.brick),
      'running' => (AppTheme.chestnut, AppTheme.bark),
      'done' => (AppTheme.okSoft, AppTheme.ok),
      _ => (AppTheme.sage, AppTheme.oliveDeep),
    };
    return Pill(label ?? status, bg: bg, fg: fg);
  }

  @override
  Widget build(BuildContext context) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 3),
        decoration: BoxDecoration(color: bg, borderRadius: BorderRadius.circular(99)),
        child: Row(mainAxisSize: MainAxisSize.min, children: [
          if (icon != null) ...[Icon(icon, size: 13, color: fg), const SizedBox(width: 4)],
          Flexible(
            child: Text(label,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(color: fg, fontSize: 12, fontWeight: FontWeight.w600)),
          ),
        ]),
      );
}

class Chip2 extends StatelessWidget {
  const Chip2(this.child, {super.key});

  final Widget child;

  @override
  Widget build(BuildContext context) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 3),
        decoration: BoxDecoration(
          color: AppTheme.paper2,
          borderRadius: BorderRadius.circular(99),
          border: Border.all(color: AppTheme.line),
        ),
        child: DefaultTextStyle.merge(style: const TextStyle(fontSize: 12.5), child: child),
      );
}

// ---- terminal -------------------------------------------------------------------------------

Color tagColor(String tag) => switch (tag) {
      'hash' => const Color(0xFFD9C47E),
      'ipfs' => const Color(0xFF8FC0AC),
      'chain' => const Color(0xFFE0A96D),
      'ledger' => const Color(0xFFC3CC9B),
      'slm' => const Color(0xFFA9C3D8),
      'error' || 'ERROR' || 'tamper' || 'FAILED' => const Color(0xFFE8836B),
      'warn' || 'WARNING' => const Color(0xFFE5C07B),
      'http' => AppTheme.dunes,
      'merkle' || 'PASSED' => const Color(0xFFB7D08A),
      'crypto' => const Color(0xFFD3B6E0),
      'check' || 'verify' => const Color(0xFF9DB36A),
      _ => AppTheme.oliveSoft,
    };

/// A dark terminal listing [lines]; sticks to the bottom while new lines arrive
/// unless the reader has scrolled up.
class TerminalView extends StatefulWidget {
  const TerminalView({super.key, required this.lines, this.showTime = true, this.fontSize = 12.5,
      this.typewriter = false, this.emptyText = 'No output yet.'});

  final List<TermLine> lines;
  final bool showTime;
  final double fontSize;

  /// Reveal the lines one by one (used by the per-stage terminal on replay).
  final bool typewriter;
  final String emptyText;

  @override
  State<TerminalView> createState() => _TerminalViewState();
}

class _TerminalViewState extends State<TerminalView> {
  final _scroll = ScrollController();
  bool _stick = true;
  int _shown = 0;
  Timer? _type;

  @override
  void initState() {
    super.initState();
    _scroll.addListener(() {
      if (!_scroll.hasClients) return;
      _stick = _scroll.position.maxScrollExtent - _scroll.offset < 40;
    });
    _startType();
  }

  void _startType() {
    _type?.cancel();
    if (!widget.typewriter) {
      _shown = widget.lines.length;
      return;
    }
    _shown = 0;
    _type = Timer.periodic(const Duration(milliseconds: 140), (timer) {
      if (!mounted) return timer.cancel();
      setState(() => _shown++);
      _toBottom();
      if (_shown >= widget.lines.length) timer.cancel();
    });
  }

  @override
  void didUpdateWidget(covariant TerminalView old) {
    super.didUpdateWidget(old);
    if (!widget.typewriter || (_type?.isActive != true && _shown >= old.lines.length)) {
      _shown = widget.lines.length;
    }
    if (_stick) _toBottom();
  }

  void _toBottom() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_scroll.hasClients) _scroll.jumpTo(_scroll.position.maxScrollExtent);
    });
  }

  @override
  void dispose() {
    _type?.cancel();
    _scroll.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final lines = widget.lines.take(_shown.clamp(0, widget.lines.length)).toList();
    final style = TextStyle(fontFamily: AppTheme.mono, fontSize: widget.fontSize, height: 1.45,
        color: Pal.termText);
    if (widget.lines.isEmpty) {
      return Padding(
        padding: const EdgeInsets.all(12),
        child: Text(widget.emptyText, style: style.copyWith(color: Pal.termDim)),
      );
    }
    return SelectionArea(
      child: ListView.builder(
        controller: _scroll,
        padding: const EdgeInsets.fromLTRB(14, 8, 14, 12),
        itemCount: lines.length + (widget.typewriter && _shown < widget.lines.length ? 1 : 0),
        itemBuilder: (context, i) {
          if (i >= lines.length) {
            return Text('▌', style: style.copyWith(color: AppTheme.oliveSoft));
          }
          final l = lines[i];
          final textColor = switch (l.status) {
            'PASSED' => const Color(0xFFB7D08A),
            'FAILED' || 'ERROR' => const Color(0xFFE8836B),
            'SKIPPED' => const Color(0xFF8C8A74),
            _ => Pal.termText,
          };
          return Padding(
            padding: const EdgeInsets.only(bottom: 1),
            child: Text.rich(
              TextSpan(children: [
                if (widget.showTime)
                  TextSpan(text: '${clock(l.t)}  ', style: const TextStyle(color: Pal.termDim)),
                TextSpan(
                    text: '${l.tag.padRight(9)} ',
                    style: TextStyle(color: tagColor(l.tag), fontWeight: FontWeight.w600)),
                TextSpan(text: l.text, style: TextStyle(color: textColor)),
              ]),
              style: style,
            ),
          );
        },
      ),
    );
  }
}

/// The three dots and title bar of a terminal window.
class TermChrome extends StatelessWidget {
  const TermChrome({super.key, required this.title, this.actions = const []});

  final String title;
  final List<Widget> actions;

  @override
  Widget build(BuildContext context) => Container(
        color: Pal.termHead,
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
        child: Row(children: [
          for (final c in const [Color(0xFFD17A63), Color(0xFFE5C07B), Color(0xFF9DB36A)])
            Container(
                width: 10,
                height: 10,
                margin: const EdgeInsets.only(right: 6),
                decoration: BoxDecoration(color: c, shape: BoxShape.circle)),
          const SizedBox(width: 8),
          Text(title,
              style: const TextStyle(color: Pal.termText, fontSize: 12.5, fontWeight: FontWeight.w600)),
          const Spacer(),
          ...actions,
        ]),
      );
}
