import 'package:flutter/material.dart';

import '../app_scope.dart';
import '../theme/app_theme.dart';
import 'case_companion_widgets.dart';

class Brand extends StatelessWidget {
  const Brand({super.key, this.onDark = false, this.subtitle});

  final bool onDark;
  final String? subtitle;

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Container(
          width: 36,
          height: 36,
          decoration: const BoxDecoration(
            shape: BoxShape.circle,
            gradient: RadialGradient(
              center: Alignment(-.35, -.4),
              colors: [Color(0xFF9AA873), AppTheme.leather],
            ),
          ),
          child: const Icon(Icons.shield_outlined, size: 19, color: Color(0xFFF6EFDD)),
        ),
        const SizedBox(width: 10),
        Flexible(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(
                'FardNama',
                style: TextStyle(
                  fontFamily: 'Georgia',
                  fontSize: 21,
                  fontWeight: FontWeight.w600,
                  color: onDark ? const Color(0xFFF5F2DE) : AppTheme.bark,
                ),
              ),
              if (subtitle != null)
                Text(subtitle!,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                        fontSize: 12,
                        color: onDark ? const Color(0xFFAEB48F) : AppTheme.inkSoft)),
            ],
          ),
        ),
      ],
    );
  }
}

class LanguageSwitch extends StatelessWidget {
  const LanguageSwitch({super.key, this.onDark = false});

  final bool onDark;

  @override
  Widget build(BuildContext context) {
    final language = AppScope.of(context).language;
    return ListenableBuilder(
      listenable: language,
      builder: (context, _) => Container(
        decoration: BoxDecoration(
          color: onDark
              ? Colors.white.withValues(alpha: .08)
              : AppTheme.bark.withValues(alpha: .06),
          borderRadius: BorderRadius.circular(999),
        ),
        padding: const EdgeInsets.all(3),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            LanguageChoice(
              label: 'EN',
              selected: !language.isUrdu,
              onDark: onDark,
              onTap: () => language.isUrdu = false,
            ),
            LanguageChoice(
              label: 'اردو',
              selected: language.isUrdu,
              onDark: onDark,
              onTap: () => language.isUrdu = true,
            ),
          ],
        ),
      ),
    );
  }
}

class PageHeading extends StatelessWidget {
  const PageHeading({super.key, required this.title, required this.description, this.trailing});

  final String title;
  final String description;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    final heading = Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(title,
            style: const TextStyle(
                color: AppTheme.bark,
                fontFamily: 'Georgia',
                fontSize: 30,
                fontWeight: FontWeight.w600)),
        const SizedBox(height: 7),
        Text(description,
            style: const TextStyle(color: AppTheme.inkSoft, fontSize: 15, height: 1.65)),
      ],
    );
    return Padding(
      padding: const EdgeInsets.only(bottom: 22),
      child: trailing == null
          ? heading
          : Wrap(
              spacing: 16,
              runSpacing: 12,
              crossAxisAlignment: WrapCrossAlignment.end,
              alignment: WrapAlignment.spaceBetween,
              children: [ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 640), child: heading),
                trailing!],
            ),
    );
  }
}

class TwoColumn extends StatelessWidget {
  const TwoColumn({super.key, required this.first, required this.second, this.breakpoint = 680});

  final Widget first;
  final Widget second;
  final double breakpoint;

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, constraints) {
        if (constraints.maxWidth < breakpoint) {
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [first, const SizedBox(height: 16), second],
          );
        }
        return Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(child: first),
            const SizedBox(width: 20),
            Expanded(child: second),
          ],
        );
      },
    );
  }
}
