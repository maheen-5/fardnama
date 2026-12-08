import 'dart:io';

/// Writes the file to the system temp folder and returns its path.
Future<String?> saveBytes(List<int> bytes, String filename, String mime) async {
  final file = File('${Directory.systemTemp.path}${Platform.pathSeparator}$filename');
  await file.writeAsBytes(bytes, flush: true);
  return file.path;
}
