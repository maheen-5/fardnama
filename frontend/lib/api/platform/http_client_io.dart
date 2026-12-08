import 'package:http/http.dart' as http;

/// Desktop and mobile: the refresh cookie is read from Set-Cookie and kept in
/// memory by ApiClient, so the session ends when the app closes.
http.Client createHttpClient() => http.Client();

const bool browserHandlesCookies = false;
