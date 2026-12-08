import 'package:http/browser_client.dart';
import 'package:http/http.dart' as http;

/// Web: the browser stores the HttpOnly refresh cookie; withCredentials makes
/// it travel with cross-origin requests to the API (CORS allows credentials
/// for the exact app origin only).
http.Client createHttpClient() => BrowserClient()..withCredentials = true;

const bool browserHandlesCookies = true;
