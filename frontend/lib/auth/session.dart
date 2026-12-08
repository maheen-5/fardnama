import 'package:flutter/foundation.dart';

import '../api/api_client.dart';
import '../api/models.dart';

enum SessionStatus { restoring, signedOut, signedIn }

/// Who is signed in. The access token lives only in [ApiClient] memory; on web
/// the refresh token is an HttpOnly cookie the app never sees, so a page
/// reload can restore the session silently.
class SessionController extends ChangeNotifier {
  SessionController(this.api) {
    api.onSessionExpired = _expired;
    api.onSessionRefreshed = (session) {
      if (user?.id != session.user.id) {
        user = session.user;
        notifyListeners();
      }
    };
  }

  final ApiClient api;

  SessionStatus status = SessionStatus.restoring;
  UserInfo? user;

  /// True after the server refused to renew the session (shown on sign-in).
  bool sessionEnded = false;

  bool get isAdmin => user?.isAdmin ?? false;

  /// Try the refresh cookie once at start-up.
  Future<void> restore() async {
    final session = await api.refreshSession();
    if (session != null) {
      user = session.user;
      status = SessionStatus.signedIn;
    } else {
      status = SessionStatus.signedOut;
    }
    notifyListeners();
  }

  Future<void> login(String email, String password) async {
    final session = await api.login(email.trim(), password);
    _signedIn(session);
  }

  Future<void> signup(String email, String password) async {
    final session = await api.signup(email.trim(), password);
    _signedIn(session);
  }

  void _signedIn(AuthSession session) {
    user = session.user;
    status = SessionStatus.signedIn;
    sessionEnded = false;
    notifyListeners();
  }

  Future<void> logout() async {
    await api.logout();
    user = null;
    status = SessionStatus.signedOut;
    notifyListeners();
  }

  void _expired() {
    if (status != SessionStatus.signedIn) return;
    api.accessToken = null;
    user = null;
    sessionEnded = true;
    status = SessionStatus.signedOut;
    notifyListeners();
  }
}
