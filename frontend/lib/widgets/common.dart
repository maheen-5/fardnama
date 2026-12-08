import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../api/api_client.dart';
import '../l10n/app_copy.dart';
import '../theme/app_theme.dart';

/// A friendly, translated explanation of an error. Never shows a stack trace
/// or "Exception:" text; the server's own message is used only where it was
/// written for users (validation, policy, conflicts).
String friendlyError(AppCopy t, Object error) {
  if (error is! ApiError) return t('errGeneric');
  final detail = error.detail;
  switch (error.kind) {
    case ApiErrorKind.network:
      return t('errNetwork').replaceAll('{url}', apiBaseUrl);
    case ApiErrorKind.unauthorized:
      return t('errSession');
    case ApiErrorKind.forbidden:
      return t('errForbidden');
    case ApiErrorKind.notFound:
      return t('errNotFound');
    case ApiErrorKind.rateLimited:
      return t('errRateLimited');
    case ApiErrorKind.tooLarge:
      return detail != null && detail.contains('character')
          ? t('errTextTooLong')
          : t('errTooLarge');
    case ApiErrorKind.unsupported:
      return t('errUnsupported');
    case ApiErrorKind.unavailable:
      if (detail != null && detail.contains('Tesseract')) return t('errOcrMissing');
      if (detail != null && detail.contains('classifier')) return t('errClassifierMissing');
      return t('errUnavailable');
    case ApiErrorKind.invalid:
    case ApiErrorKind.conflict:
      return detail ?? t('errGeneric');
    case ApiErrorKind.server:
      return t('errGeneric');
  }
}

class ErrorBanner extends StatelessWidget {
  const ErrorBanner({super.key, required this.message, this.onRetry, this.retryLabel});

  final String message;
  final VoidCallback? onRetry;
  final String? retryLabel;

  @override
  Widget build(BuildContext context) {
    return Container(
      key: const ValueKey('error-banner'),
      width: double.infinity,
      margin: const EdgeInsets.only(bottom: 14),
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
      decoration: BoxDecoration(
        color: AppTheme.failSoft,
        border: Border.all(color: AppTheme.fail.withValues(alpha: .35)),
        borderRadius: BorderRadius.circular(10),
      ),
      child: Row(
        children: [
          const Icon(Icons.error_outline, color: AppTheme.fail, size: 20),
          const SizedBox(width: 10),
          Expanded(
            child: Text(message,
                style: const TextStyle(color: AppTheme.bark, fontSize: 13.5, height: 1.5)),
          ),
          if (onRetry != null) ...[
            const SizedBox(width: 8),
            TextButton(onPressed: onRetry, child: Text(retryLabel ?? 'Retry')),
          ],
        ],
      ),
    );
  }
}

class InfoBanner extends StatelessWidget {
  const InfoBanner({super.key, required this.message, this.icon = Icons.info_outline,
      this.color = AppTheme.oliveDeep, this.background = AppTheme.sage2});

  final String message;
  final IconData icon;
  final Color color;
  final Color background;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      margin: const EdgeInsets.only(bottom: 14),
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
      decoration: BoxDecoration(
        color: background,
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: color.withValues(alpha: .25)),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(icon, color: color, size: 19),
          const SizedBox(width: 10),
          Expanded(
            child: Text(message,
                style: const TextStyle(color: AppTheme.bark, fontSize: 13.5, height: 1.5)),
          ),
        ],
      ),
    );
  }
}

/// A pulsing grey block shown while data loads.
class Skeleton extends StatefulWidget {
  const Skeleton({super.key, this.height = 16, this.width = double.infinity, this.radius = 8});

  final double height;
  final double width;
  final double radius;

  @override
  State<Skeleton> createState() => _SkeletonState();
}

class _SkeletonState extends State<Skeleton> with SingleTickerProviderStateMixin {
  late final AnimationController _controller = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 900),
  )..repeat(reverse: true);

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return FadeTransition(
      opacity: Tween(begin: .45, end: 1.0).animate(_controller),
      child: Container(
        height: widget.height,
        width: widget.width,
        decoration: BoxDecoration(
          color: AppTheme.sage,
          borderRadius: BorderRadius.circular(widget.radius),
        ),
      ),
    );
  }
}

class SkeletonList extends StatelessWidget {
  const SkeletonList({super.key, this.rows = 3});

  final int rows;

  @override
  Widget build(BuildContext context) {
    return Column(
      key: const ValueKey('loading'),
      children: [
        for (var i = 0; i < rows; i++)
          const Padding(
            padding: EdgeInsets.symmetric(vertical: 8),
            child: Row(
              children: [
                Skeleton(width: 40, height: 40, radius: 20),
                SizedBox(width: 14),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Skeleton(height: 14),
                      SizedBox(height: 8),
                      Skeleton(height: 12, width: 180),
                    ],
                  ),
                ),
              ],
            ),
          ),
      ],
    );
  }
}

class EmptyState extends StatelessWidget {
  const EmptyState({super.key, required this.icon, required this.title, this.body, this.action});

  final IconData icon;
  final String title;
  final String? body;
  final Widget? action;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 28, horizontal: 12),
      child: Column(
        children: [
          Icon(icon, size: 38, color: AppTheme.oliveSoft),
          const SizedBox(height: 12),
          Text(title,
              textAlign: TextAlign.center,
              style: const TextStyle(
                  color: AppTheme.bark, fontSize: 15, fontWeight: FontWeight.w600)),
          if (body != null) ...[
            const SizedBox(height: 6),
            Text(body!,
                textAlign: TextAlign.center,
                style: const TextStyle(color: AppTheme.inkSoft, fontSize: 13, height: 1.55)),
          ],
          if (action != null) ...[const SizedBox(height: 14), action!],
        ],
      ),
    );
  }
}

String shortHash(String? value, [int head = 10]) {
  if (value == null || value.isEmpty) return '—';
  final clean = value.startsWith('0x') ? value.substring(2) : value;
  if (clean.length <= head + 6) return value;
  return '${value.startsWith('0x') ? '0x' : ''}${clean.substring(0, head)}…${clean.substring(clean.length - 4)}';
}

String shortId(String value) => value.length > 8 ? value.substring(0, 8) : value;

String formatBytes(int bytes) {
  if (bytes < 1024) return '$bytes B';
  if (bytes < 1024 * 1024) return '${(bytes / 1024).toStringAsFixed(1)} KB';
  return '${(bytes / (1024 * 1024)).toStringAsFixed(1)} MB';
}

String formatDate(DateTime? moment, {bool seconds = false}) {
  if (moment == null) return '—';
  String two(int n) => n.toString().padLeft(2, '0');
  const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct',
      'Nov', 'Dec'];
  final time = '${two(moment.hour)}:${two(moment.minute)}${seconds ? ':${two(moment.second)}' : ''}';
  return '${moment.day} ${months[moment.month - 1]} ${moment.year} · $time';
}

/// A monospace hash with an optional copy button; shows the full value when
/// [full] is true (wrapping), otherwise a short preview.
class HashText extends StatelessWidget {
  const HashText({super.key, required this.value, this.full = false, this.copyable = true,
      this.color = AppTheme.bark, this.size = 12.5, this.copiedLabel = 'Copied'});

  final String value;
  final bool full;
  final bool copyable;
  final Color color;
  final double size;
  final String copiedLabel;

  @override
  Widget build(BuildContext context) {
    final text = SelectableText(
      full ? value : shortHash(value),
      style: TextStyle(fontFamily: AppTheme.mono, fontSize: size, color: color, height: 1.4),
    );
    if (!copyable || value.isEmpty) return text;
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Flexible(child: Directionality(textDirection: TextDirection.ltr, child: text)),
        IconButton(
          tooltip: 'Copy',
          visualDensity: VisualDensity.compact,
          iconSize: 16,
          color: AppTheme.oliveDeep,
          icon: const Icon(Icons.copy_rounded),
          onPressed: () async {
            await Clipboard.setData(ClipboardData(text: value));
            if (context.mounted) {
              ScaffoldMessenger.of(context).showSnackBar(
                SnackBar(content: Text(copiedLabel), duration: const Duration(seconds: 1)),
              );
            }
          },
        ),
      ],
    );
  }
}

enum StageState { ok, warn, off, fail, running }

extension StageStateStyle on StageState {
  Color get color => switch (this) {
        StageState.ok => AppTheme.ok,
        StageState.warn => AppTheme.warn,
        StageState.off => AppTheme.off,
        StageState.fail => AppTheme.fail,
        StageState.running => AppTheme.olive,
      };

  Color get soft => switch (this) {
        StageState.ok => AppTheme.okSoft,
        StageState.warn => AppTheme.warnSoft,
        StageState.off => AppTheme.offSoft,
        StageState.fail => AppTheme.failSoft,
        StageState.running => AppTheme.sage2,
      };

  IconData get icon => switch (this) {
        StageState.ok => Icons.check_rounded,
        StageState.warn => Icons.priority_high_rounded,
        StageState.off => Icons.remove_rounded,
        StageState.fail => Icons.close_rounded,
        StageState.running => Icons.more_horiz_rounded,
      };
}

/// A pill such as "Integrity verified" or "Anchoring disabled".
class StatusPill extends StatelessWidget {
  const StatusPill({super.key, required this.label, required this.state, this.icon});

  final String label;
  final StageState state;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: state.soft,
        borderRadius: BorderRadius.circular(999),
        border: Border.all(color: state.color.withValues(alpha: .35)),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon ?? state.icon, size: 14, color: state.color),
          const SizedBox(width: 5),
          Text(label,
              style: TextStyle(color: state.color, fontSize: 12, fontWeight: FontWeight.w600)),
        ],
      ),
    );
  }
}

/// Large PASS / FAIL badge for verification results (presentation size).
class PassFailBadge extends StatelessWidget {
  const PassFailBadge({super.key, required this.label, required this.state, this.detail});

  final String label;
  final StageState state;
  final String? detail;

  @override
  Widget build(BuildContext context) {
    return AnimatedContainer(
      duration: const Duration(milliseconds: 300),
      padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 14),
      decoration: BoxDecoration(
        color: state.soft,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: state.color, width: 2),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(state.icon, color: state.color, size: 30),
          const SizedBox(width: 10),
          Flexible(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(label,
                    style: TextStyle(
                        color: state.color, fontSize: 22, fontWeight: FontWeight.w800,
                        letterSpacing: .5)),
                if (detail != null)
                  Text(detail!,
                      style: const TextStyle(color: AppTheme.bark, fontSize: 13, height: 1.4)),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
