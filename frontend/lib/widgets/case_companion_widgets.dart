import 'dart:async';

import 'package:flutter/material.dart';

import '../l10n/app_copy.dart';
import '../theme/app_theme.dart';

// Presentational building blocks shared by the victim screens. They hold no
// app state of their own (except the SOS dialog's short simulated delay).

class LanguageChoice extends StatelessWidget {
  const LanguageChoice({
    super.key,
    required this.label,
    required this.selected,
    required this.onDark,
    required this.onTap,
  });

  final String label;
  final bool selected;
  final bool onDark;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return InkWell(
      borderRadius: BorderRadius.circular(999),
      onTap: onTap,
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
        decoration: BoxDecoration(
          color: selected ? AppTheme.dunes : Colors.transparent,
          borderRadius: BorderRadius.circular(999),
        ),
        child: Text(
          label,
          style: TextStyle(
            color: selected
                ? AppTheme.bark
                : onDark
                    ? const Color(0xFFB9C29A)
                    : AppTheme.inkSoft,
            fontSize: 11,
            fontWeight: FontWeight.w700,
          ),
        ),
      ),
    );
  }
}

class NoticeItem extends StatelessWidget {
  const NoticeItem({
    super.key,
    required this.iconText,
    required this.title,
    required this.body,
  });

  final String iconText;
  final String title;
  final String body;

  @override
  Widget build(BuildContext context) {
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Container(
          width: 30,
          height: 30,
          alignment: Alignment.center,
          decoration: BoxDecoration(
            color: AppTheme.sage,
            borderRadius: BorderRadius.circular(9),
          ),
          child: Text(iconText, style: const TextStyle(fontSize: 14)),
        ),
        const SizedBox(width: 12),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                title,
                style: const TextStyle(
                  color: AppTheme.bark,
                  fontSize: 15,
                  fontWeight: FontWeight.w600,
                ),
              ),
              const SizedBox(height: 2),
              Text(
                body,
                style: const TextStyle(
                  color: AppTheme.inkSoft,
                  fontSize: 13.5,
                  height: 1.6,
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }
}

class SectionCard extends StatelessWidget {
  const SectionCard({super.key, required this.child, this.title, this.subtitle});

  final String? title;
  final String? subtitle;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      decoration: BoxDecoration(
        color: AppTheme.paper,
        border: Border.all(color: AppTheme.line),
        borderRadius: BorderRadius.circular(14),
        boxShadow: [
          BoxShadow(
            color: AppTheme.bark.withValues(alpha: .06),
            blurRadius: 18,
            offset: const Offset(0, 6),
          ),
        ],
      ),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(13),
        child: Stack(
          children: [
            Padding(
              padding: const EdgeInsetsDirectional.fromSTEB(27, 22, 24, 22),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  if (title != null) ...[
                    Text(
                      title!,
                      style: const TextStyle(
                        color: AppTheme.bark,
                        fontSize: 17.5,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    if (subtitle != null) ...[
                      const SizedBox(height: 4),
                      Padding(
                        padding: const EdgeInsets.only(bottom: 15),
                        child: Text(
                          subtitle!,
                          style: const TextStyle(
                            color: AppTheme.inkSoft,
                            fontSize: 13.5,
                          ),
                        ),
                      ),
                    ] else
                      const SizedBox(height: 12),
                  ],
                  child,
                ],
              ),
            ),
            const PositionedDirectional(
              start: 0,
              top: 0,
              bottom: 0,
              child: SizedBox(
                width: 3,
                child: ColoredBox(color: AppTheme.olive),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class FieldRow extends StatelessWidget {
  const FieldRow({
    super.key,
    required this.label,
    required this.value,
    this.last = false,
  });

  final String label;
  final String value;
  final bool last;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(vertical: 9),
      decoration: BoxDecoration(
        border: last
            ? null
            : const Border(bottom: BorderSide(color: AppTheme.line)),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Expanded(
            child: Text(
              label,
              style: const TextStyle(
                color: AppTheme.inkSoft,
                fontSize: 13.5,
              ),
            ),
          ),
          const SizedBox(width: 12),
          Flexible(
            child: Text(
              value,
              textAlign: TextAlign.end,
              style: const TextStyle(
                color: AppTheme.bark,
                fontSize: 13.5,
                fontWeight: FontWeight.w500,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class Recommendation extends StatelessWidget {
  const Recommendation({super.key, required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      decoration: BoxDecoration(
        color: AppTheme.sage2,
        borderRadius: BorderRadius.circular(10),
      ),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(10),
        child: Stack(
          children: [
            Padding(
              padding: const EdgeInsetsDirectional.fromSTEB(16, 14, 16, 14),
              child: Text(
                text,
                style: const TextStyle(
                  color: AppTheme.bark,
                  fontSize: 13.5,
                  height: 1.7,
                ),
              ),
            ),
            const PositionedDirectional(
              start: 0,
              top: 0,
              bottom: 0,
              child: SizedBox(
                width: 3,
                child: ColoredBox(color: AppTheme.olive),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class Disclaimer extends StatelessWidget {
  const Disclaimer({super.key, required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 15, vertical: 12),
      decoration: BoxDecoration(
        color: AppTheme.sage2,
        border: Border.all(color: const Color(0xFFD9E2C6)),
        borderRadius: BorderRadius.circular(10),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Icon(Icons.info_outline, color: AppTheme.oliveDeep, size: 17),
          const SizedBox(width: 9),
          Expanded(
            child: Text(
              text,
              style: const TextStyle(
                color: AppTheme.inkSoft,
                fontSize: 13,
                height: 1.55,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class SeverityRow extends StatelessWidget {
  const SeverityRow(this.label, this.color, {super.key});

  final String label;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(
        children: [
          SizedBox(
            width: 70,
            child: Text(
              label,
              style: const TextStyle(
                color: AppTheme.inkSoft,
                fontSize: 13,
                fontWeight: FontWeight.w600,
              ),
            ),
          ),
          Expanded(
            child: ClipRRect(
              borderRadius: BorderRadius.circular(7),
              child: LinearProgressIndicator(
                value: 1,
                minHeight: 14,
                backgroundColor: AppTheme.sage,
                valueColor: AlwaysStoppedAnimation(color),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class TimelineEvent extends StatelessWidget {
  const TimelineEvent({
    super.key,
    required this.date,
    required this.title,
    required this.detail,
    required this.isCritical,
    required this.isLast,
  });

  final String date;
  final String title;
  final String detail;
  final bool isCritical;
  final bool isLast;

  @override
  Widget build(BuildContext context) {
    final dotColor = isCritical ? AppTheme.brick : AppTheme.chestnut;
    return IntrinsicHeight(
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          SizedBox(
            width: 24,
            child: Column(
              children: [
                Container(
                  width: 13,
                  height: 13,
                  margin: const EdgeInsets.only(top: 4),
                  decoration: BoxDecoration(
                    color: dotColor,
                    shape: BoxShape.circle,
                    border: Border.all(color: Colors.white, width: 2),
                    boxShadow: [BoxShadow(color: dotColor, spreadRadius: .5)],
                  ),
                ),
                if (!isLast)
                  Expanded(
                    child: Container(
                      width: 1.5,
                      color: AppTheme.line,
                      margin: const EdgeInsets.symmetric(vertical: 3),
                    ),
                  ),
              ],
            ),
          ),
          const SizedBox(width: 4),
          Expanded(
            child: Padding(
              padding: EdgeInsets.only(bottom: isLast ? 0 : 23),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    date,
                    textDirection: TextDirection.ltr,
                    style: const TextStyle(
                      color: AppTheme.inkSoft,
                      fontSize: 12.5,
                    ),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    title,
                    style: const TextStyle(
                      color: AppTheme.bark,
                      fontSize: 15,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  Text(
                    detail,
                    style: const TextStyle(
                      color: AppTheme.inkSoft,
                      fontSize: 13.5,
                      height: 1.6,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class SosDialog extends StatefulWidget {
  const SosDialog({super.key, required this.copy});

  final AppCopy copy;

  @override
  State<SosDialog> createState() => _SosDialogState();
}

class _SosDialogState extends State<SosDialog> {
  bool _showPlaces = false;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _timer = Timer(const Duration(milliseconds: 1000), () {
      if (mounted) setState(() => _showPlaces = true);
    });
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  String t(String key) => widget.copy(key);

  @override
  Widget build(BuildContext context) {
    return Dialog(
      backgroundColor: Colors.transparent,
      insetPadding: const EdgeInsets.all(20),
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 480),
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 26, vertical: 28),
          decoration: BoxDecoration(
            color: Colors.white,
            borderRadius: BorderRadius.circular(18),
          ),
          child: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Container(
                  width: 64,
                  height: 64,
                  decoration: const BoxDecoration(
                    color: AppTheme.sage,
                    shape: BoxShape.circle,
                  ),
                  child: const Icon(
                    Icons.favorite_border,
                    color: AppTheme.oliveDeep,
                    size: 28,
                  ),
                ),
                const SizedBox(height: 14),
                Text(
                  t(_showPlaces ? 'sharedStatus' : 'sendingLocation'),
                  textAlign: TextAlign.center,
                  style: const TextStyle(
                    color: AppTheme.bark,
                    fontFamily: 'Georgia',
                    fontSize: 19,
                    fontWeight: FontWeight.w600,
                  ),
                ),
                const SizedBox(height: 8),
                Text(
                  t('alertingContacts'),
                  textAlign: TextAlign.center,
                  style: const TextStyle(
                    color: AppTheme.inkSoft,
                    fontSize: 13,
                    height: 1.6,
                  ),
                ),
                if (_showPlaces) ...[
                  const SizedBox(height: 16),
                  Align(
                    alignment: AlignmentDirectional.centerStart,
                    child: Text(
                      t('nearbyPlaces'),
                      style: const TextStyle(
                        color: AppTheme.bark,
                        fontSize: 13.5,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ),
                  _SafePlace(t('fiaCentre'), t('aabpara'), '0.8 km'),
                  _SafePlace(t('policeStation'), t('open24h'), '1.1 km'),
                  _SafePlace(t('shifaHospital'), t('emergencyWard'), '2.4 km'),
                  _SafePlace(t('centaurus'), t('publicPlace'), '1.6 km'),
                ] else ...[
                  const SizedBox(height: 12),
                  const LinearProgressIndicator(
                    color: AppTheme.olive,
                    backgroundColor: AppTheme.sage,
                  ),
                ],
                const SizedBox(height: 18),
                SizedBox(
                  width: double.infinity,
                  child: FilledButton(
                    onPressed: () => Navigator.of(context).pop(),
                    child: Text(t('close')),
                  ),
                ),
                const SizedBox(height: 14),
                Text(
                  t('sosDisclaimer'),
                  textAlign: TextAlign.center,
                  style: const TextStyle(
                    color: AppTheme.inkSoft,
                    fontSize: 11,
                    height: 1.5,
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _SafePlace extends StatelessWidget {
  const _SafePlace(this.name, this.detail, this.distance);

  final String name;
  final String detail;
  final String distance;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(vertical: 10),
      decoration: const BoxDecoration(
        border: Border(top: BorderSide(color: AppTheme.line)),
      ),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  name,
                  style: const TextStyle(
                    color: AppTheme.bark,
                    fontSize: 13.5,
                    fontWeight: FontWeight.w600,
                  ),
                ),
                Text(
                  detail,
                  style: const TextStyle(
                    color: AppTheme.inkSoft,
                    fontSize: 12.5,
                  ),
                ),
              ],
            ),
          ),
          Text(
            distance,
            textDirection: TextDirection.ltr,
            style: const TextStyle(
              color: AppTheme.oliveDeep,
              fontSize: 12.5,
              fontWeight: FontWeight.w600,
            ),
          ),
        ],
      ),
    );
  }
}
