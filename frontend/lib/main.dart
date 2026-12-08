import 'package:flutter/material.dart';

import 'api/api_client.dart';
import 'app_scope.dart';
import 'auth/session.dart';
import 'screens/admin/admin_console.dart';
import 'screens/auth/auth_screens.dart';
import 'screens/victim/victim_shell.dart';
import 'theme/app_theme.dart';

void main() {
  runApp(FardNamaApp(api: ApiClient()));
}

class FardNamaApp extends StatefulWidget {
  const FardNamaApp({super.key, required this.api, this.adminPollInterval});

  final ApiClient api;

  /// Overridden in tests.
  final Duration? adminPollInterval;

  @override
  State<FardNamaApp> createState() => _FardNamaAppState();
}

class _FardNamaAppState extends State<FardNamaApp> {
  late final SessionController _session = SessionController(widget.api);
  final LanguageController _language = LanguageController();

  @override
  void initState() {
    super.initState();
    _session.restore();
  }

  @override
  void dispose() {
    _session.dispose();
    _language.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AppScope(
      api: widget.api,
      session: _session,
      language: _language,
      child: ListenableBuilder(
        listenable: _language,
        builder: (context, _) => MaterialApp(
          title: 'FardNama',
          debugShowCheckedModeBanner: false,
          theme: AppTheme.theme,
          builder: (context, child) => Directionality(
            textDirection: _language.isUrdu ? TextDirection.rtl : TextDirection.ltr,
            child: child!,
          ),
          home: AuthGate(adminPollInterval: widget.adminPollInterval),
        ),
      ),
    );
  }
}

/// restore session → privacy notice → sign in → victim app or System Console.
class AuthGate extends StatefulWidget {
  const AuthGate({super.key, this.adminPollInterval});

  final Duration? adminPollInterval;

  @override
  State<AuthGate> createState() => _AuthGateState();
}

class _AuthGateState extends State<AuthGate> {
  bool _noticeAccepted = false;

  @override
  Widget build(BuildContext context) {
    final session = AppScope.of(context).session;
    return ListenableBuilder(
      listenable: session,
      builder: (context, _) {
        final Widget page = switch (session.status) {
          SessionStatus.restoring => const Scaffold(
              backgroundColor: AppTheme.beige,
              body: Center(child: CircularProgressIndicator(color: AppTheme.olive)),
            ),
          SessionStatus.signedIn when session.isAdmin => AdminConsole(
              key: ValueKey('admin-${session.user!.id}'),
              livePollInterval: widget.adminPollInterval ?? const Duration(seconds: 5)),
          SessionStatus.signedIn => VictimShell(key: ValueKey('victim-${session.user!.id}')),
          SessionStatus.signedOut when !_noticeAccepted => Scaffold(
              key: const ValueKey('consent'),
              body: ConsentScreen(onAccepted: () => setState(() => _noticeAccepted = true))),
          // Keyed so a session that just ended always shows a fresh sign-in page.
          SessionStatus.signedOut => Scaffold(
              key: ValueKey('auth-${session.sessionEnded}'),
              body: const AuthScreen()),
        };
        return AnimatedSwitcher(duration: const Duration(milliseconds: 250), child: page);
      },
    );
  }
}
