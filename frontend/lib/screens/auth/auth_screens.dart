import 'package:flutter/material.dart';

import '../../app_scope.dart';
import '../../l10n/app_copy.dart';
import '../../theme/app_theme.dart';
import '../../widgets/case_companion_widgets.dart';
import '../../widgets/common.dart';
import '../../widgets/layout.dart';

/// Background and card shared by the consent notice and the sign-in screen.
class GateFrame extends StatelessWidget {
  const GateFrame({super.key, required this.children});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final narrow = MediaQuery.of(context).size.width < 560;
    return Container(
      decoration: const BoxDecoration(
        gradient: RadialGradient(
          center: Alignment(-.85, -.95),
          radius: 1.4,
          colors: [Color(0xFFE2E7D3), AppTheme.beige],
        ),
      ),
      child: SafeArea(
        child: Stack(
          children: [
            const PositionedDirectional(top: 18, end: 22, child: LanguageSwitch()),
            Center(
              child: SingleChildScrollView(
                padding: const EdgeInsets.fromLTRB(18, 70, 18, 24),
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 540),
                  child: Container(
                    padding: EdgeInsets.all(narrow ? 22 : 36),
                    decoration: BoxDecoration(
                      color: AppTheme.paper,
                      borderRadius: BorderRadius.circular(20),
                      border: Border.all(color: AppTheme.line),
                      boxShadow: [
                        BoxShadow(
                          color: AppTheme.bark.withValues(alpha: .14),
                          blurRadius: 42,
                          offset: const Offset(0, 18),
                        ),
                      ],
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: children,
                    ),
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

const _titleStyle = TextStyle(
    color: AppTheme.bark, fontFamily: 'Georgia', fontSize: 24, fontWeight: FontWeight.w600);
const _subtitleStyle = TextStyle(color: AppTheme.inkSoft, fontSize: 14, height: 1.65);

class ConsentScreen extends StatefulWidget {
  const ConsentScreen({super.key, required this.onAccepted});

  final VoidCallback onAccepted;

  @override
  State<ConsentScreen> createState() => _ConsentScreenState();
}

class _ConsentScreenState extends State<ConsentScreen> {
  bool _accepted = false;

  @override
  Widget build(BuildContext context) {
    final t = AppScope.of(context).language.copy;
    const items = [
      ('§', 'pecaAligned', 'pecaBody'),
      ('🔒', 'privateTitle', 'privateBody'),
      ('✋', 'noAutoTitle', 'noAutoBody'),
      ('🕊', 'deleteTitle', 'deleteBody'),
      ('🪪', 'caseIdTitle', 'caseIdBody'),
      ('☎', 'emergencyTitle', 'emergencyBody'),
    ];
    return GateFrame(children: [
      const Brand(),
      const SizedBox(height: 22),
      Text(t('beforeContinue'), style: _titleStyle),
      const SizedBox(height: 6),
      Text(t('readRights'), style: _subtitleStyle),
      const SizedBox(height: 16),
      for (final item in items) ...[
        NoticeItem(iconText: item.$1, title: t(item.$2), body: t(item.$3)),
        const SizedBox(height: 14),
      ],
      Material(
        color: Colors.transparent,
        child: CheckboxListTile(
          key: const ValueKey('accept-notice'),
          contentPadding: EdgeInsets.zero,
          controlAffinity: ListTileControlAffinity.leading,
          activeColor: AppTheme.olive,
          value: _accepted,
          onChanged: (value) => setState(() => _accepted = value ?? false),
          title: Text(t('agreeNotice'),
              style: const TextStyle(color: AppTheme.inkSoft, fontSize: 13.5)),
        ),
      ),
      const SizedBox(height: 6),
      SizedBox(
        width: double.infinity,
        child: FilledButton(
          key: const ValueKey('notice-continue'),
          onPressed: _accepted ? widget.onAccepted : null,
          child: Text(t('continue')),
        ),
      ),
    ]);
  }
}

/// Sign in, or create a victim account. Errors are generic on purpose.
class AuthScreen extends StatefulWidget {
  const AuthScreen({super.key});

  @override
  State<AuthScreen> createState() => _AuthScreenState();
}

class _AuthScreenState extends State<AuthScreen> {
  final _email = TextEditingController();
  final _password = TextEditingController();
  final _confirm = TextEditingController();
  bool _signup = false;
  bool _showPassword = false;
  bool _busy = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _password.addListener(() => setState(() {}));
  }

  @override
  void dispose() {
    _email.dispose();
    _password.dispose();
    _confirm.dispose();
    super.dispose();
  }

  Future<void> _submit(AppCopy t) async {
    final email = _email.text.trim();
    final password = _password.text;
    if (email.isEmpty || password.isEmpty) {
      setState(() => _error = t('authFillBoth'));
      return;
    }
    if (_signup) {
      final problem = passwordProblem(t, password, email);
      if (problem != null) {
        setState(() => _error = problem);
        return;
      }
      if (_confirm.text != password) {
        setState(() => _error = t('authMismatch'));
        return;
      }
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    final session = AppScope.of(context).session;
    try {
      if (_signup) {
        await session.signup(email, password);
      } else {
        await session.login(email, password);
      }
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = _signup ? friendlyError(t, error) : _loginError(t, error));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  String _loginError(AppCopy t, Object error) {
    final message = friendlyError(t, error);
    // One generic message for unknown email, wrong password or a locked account.
    return message == t('errSession') ? t('authFailed') : message;
  }

  @override
  Widget build(BuildContext context) {
    final scope = AppScope.of(context);
    final t = scope.language.copy;
    final strength = passwordStrength(_password.text);
    InputDecoration field(String hint, {Widget? suffix}) => InputDecoration(
          hintText: hint,
          filled: true,
          fillColor: AppTheme.paper2,
          suffixIcon: suffix,
          contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 13),
          enabledBorder: OutlineInputBorder(
            borderRadius: BorderRadius.circular(10),
            borderSide: const BorderSide(color: AppTheme.line),
          ),
          focusedBorder: OutlineInputBorder(
            borderRadius: BorderRadius.circular(10),
            borderSide: const BorderSide(color: AppTheme.olive),
          ),
        );
    Widget label(String text) => Padding(
          padding: const EdgeInsets.only(bottom: 6, top: 14),
          child: Text(text,
              style: const TextStyle(
                  color: AppTheme.bark, fontSize: 13, fontWeight: FontWeight.w600)),
        );
    final eye = IconButton(
      tooltip: t(_showPassword ? 'hidePassword' : 'showPassword'),
      icon: Icon(_showPassword ? Icons.visibility_off_outlined : Icons.visibility_outlined),
      onPressed: () => setState(() => _showPassword = !_showPassword),
    );

    return GateFrame(children: [
      const Brand(),
      const SizedBox(height: 22),
      Text(t(_signup ? 'createAccount' : 'welcomeBack'), style: _titleStyle),
      const SizedBox(height: 6),
      Text(t(_signup ? 'signupSub' : 'loginSub'), style: _subtitleStyle),
      const SizedBox(height: 10),
      if (scope.session.sessionEnded && !_signup)
        InfoBanner(message: t('errSession'), icon: Icons.lock_clock_outlined),
      if (_error != null) ErrorBanner(message: _error!),
      AutofillGroup(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            label(t('email')),
            TextField(
              key: const ValueKey('email'),
              controller: _email,
              keyboardType: TextInputType.emailAddress,
              textDirection: TextDirection.ltr,
              autofillHints: const [AutofillHints.email],
              decoration: field('name@example.org'),
            ),
            label(t('password')),
            TextField(
              key: const ValueKey('password'),
              controller: _password,
              obscureText: !_showPassword,
              textDirection: TextDirection.ltr,
              autofillHints: [_signup ? AutofillHints.newPassword : AutofillHints.password],
              decoration: field('••••••••••', suffix: eye),
              onSubmitted: (_) => _signup ? null : _submit(t),
            ),
            if (_signup) ...[
              const SizedBox(height: 8),
              _StrengthMeter(strength: strength, label: t('strength$strength')),
              const SizedBox(height: 4),
              Text(t('passwordRules'),
                  style: const TextStyle(color: AppTheme.inkSoft, fontSize: 12.5, height: 1.5)),
              label(t('confirmPassword')),
              TextField(
                key: const ValueKey('confirm'),
                controller: _confirm,
                obscureText: !_showPassword,
                textDirection: TextDirection.ltr,
                decoration: field('••••••••••'),
                onSubmitted: (_) => _submit(t),
              ),
            ],
          ],
        ),
      ),
      const SizedBox(height: 20),
      SizedBox(
        width: double.infinity,
        child: FilledButton(
          key: const ValueKey('auth-submit'),
          onPressed: _busy ? null : () => _submit(t),
          child: _busy
              ? const SizedBox(
                  width: 18, height: 18,
                  child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white))
              : Text(t(_signup ? 'signUp' : 'login')),
        ),
      ),
      const SizedBox(height: 10),
      Center(
        child: TextButton(
          key: const ValueKey('auth-toggle'),
          onPressed: _busy
              ? null
              : () => setState(() {
                    _signup = !_signup;
                    _error = null;
                  }),
          child: Text(t(_signup ? 'haveAccount' : 'noAccount')),
        ),
      ),
      const SizedBox(height: 6),
      Text(t('loginNote'), style: const TextStyle(
          color: AppTheme.inkSoft, fontSize: 12, height: 1.55)),
    ]);
  }
}

/// 0 (empty) to 4 (strong). A hint only; the server enforces the policy.
int passwordStrength(String password) {
  if (password.isEmpty) return 0;
  var score = 0;
  if (password.length >= 10) score++;
  if (password.length >= 14) score++;
  final classes = [
    RegExp(r'[a-z]'), RegExp(r'[A-Z]'), RegExp(r'[0-9]'), RegExp(r'[^A-Za-z0-9]'),
  ].where((r) => r.hasMatch(password)).length;
  if (classes >= 2) score++;
  if (classes >= 3) score++;
  if (password.length < 10) score = 1;
  return score.clamp(1, 4);
}

/// The same rules the server applies, checked early so the user gets a quick
/// answer. Returns null when the password is acceptable.
String? passwordProblem(AppCopy t, String password, String email) {
  if (password.length < 10) return t('pwTooShort');
  if (password.length > 128) return t('pwTooLong');
  if (password.toLowerCase() == email.toLowerCase()) return t('pwIsEmail');
  return null;
}

class _StrengthMeter extends StatelessWidget {
  const _StrengthMeter({required this.strength, required this.label});

  final int strength;
  final String label;

  @override
  Widget build(BuildContext context) {
    final color = switch (strength) {
      0 || 1 => AppTheme.fail,
      2 => AppTheme.warn,
      _ => AppTheme.ok,
    };
    return Row(
      children: [
        for (var i = 1; i <= 4; i++)
          Expanded(
            child: AnimatedContainer(
              duration: const Duration(milliseconds: 200),
              height: 6,
              margin: const EdgeInsetsDirectional.only(end: 4),
              decoration: BoxDecoration(
                color: i <= strength ? color : AppTheme.sage,
                borderRadius: BorderRadius.circular(3),
              ),
            ),
          ),
        const SizedBox(width: 8),
        Text(label, style: TextStyle(color: color, fontSize: 12.5, fontWeight: FontWeight.w600)),
      ],
    );
  }
}
