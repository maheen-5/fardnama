// Chooses the HTTP client for the platform: a browser client that sends the
// HttpOnly refresh cookie on web, a plain IO client elsewhere.
export 'http_client_io.dart' if (dart.library.js_interop) 'http_client_web.dart';
