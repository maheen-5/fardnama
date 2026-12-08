import 'package:flutter/widgets.dart';

import 'api/api_client.dart';
import 'auth/session.dart';
import 'l10n/app_copy.dart';

/// The interface language (English or Urdu, right-to-left).
class LanguageController extends ChangeNotifier {
  bool _isUrdu = false;

  bool get isUrdu => _isUrdu;
  AppCopy get copy => AppCopy(_isUrdu);

  set isUrdu(bool value) {
    if (value == _isUrdu) return;
    _isUrdu = value;
    notifyListeners();
  }
}

/// Makes the API client, the session and the language available below it.
class AppScope extends InheritedWidget {
  const AppScope({
    super.key,
    required this.api,
    required this.session,
    required this.language,
    required super.child,
  });

  final ApiClient api;
  final SessionController session;
  final LanguageController language;

  static AppScope of(BuildContext context) {
    final scope = context.dependOnInheritedWidgetOfExactType<AppScope>();
    assert(scope != null, 'AppScope missing above this widget');
    return scope!;
  }

  @override
  bool updateShouldNotify(AppScope oldWidget) =>
      api != oldWidget.api ||
      session != oldWidget.session ||
      language != oldWidget.language;
}
