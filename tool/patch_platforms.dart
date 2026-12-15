// Applies Folder Selector's changes to the platform folders that
// `flutter create` generates. Safe to run more than once.
import 'dart:io';

void main() {
  _patchAndroid();
  _patchWindows();
  _patchLinux();
  stdout.writeln('Platform files patched.');
}

const _title = 'Folder Selector';

void _edit(String path, String Function(String) change) {
  final file = File(path);
  if (!file.existsSync()) return;
  final before = file.readAsStringSync();
  final after = change(before);
  if (after != before) {
    file.writeAsStringSync(after);
    stdout.writeln('  patched $path');
  }
}

void _patchAndroid() {
  _edit('android/app/src/main/AndroidManifest.xml', (m) {
    m = m.replaceAll(
        'android:label="folder_selector"', 'android:label="$_title"');
    if (!m.contains('MANAGE_EXTERNAL_STORAGE')) {
      m = m.replaceFirst('<application', '''
<uses-permission android:name="android.permission.READ_EXTERNAL_STORAGE" android:maxSdkVersion="32" />
    <uses-permission android:name="android.permission.MANAGE_EXTERNAL_STORAGE" />

    <application
        android:requestLegacyExternalStorage="true"''');
    }
    return m;
  });

  // Replace the generated MainActivity with one that can open a folder in
  // the system Files app.
  final kotlinRoot = Directory('android/app/src/main/kotlin');
  if (!Directory('android').existsSync()) return;
  File? activity;
  if (kotlinRoot.existsSync()) {
    for (final e in kotlinRoot.listSync(recursive: true)) {
      if (e is File && e.path.endsWith('MainActivity.kt')) activity = e;
    }
  }
  activity ??= File(
      'android/app/src/main/kotlin/com/kgmeister/folder_selector/MainActivity.kt');
  final package = RegExp(r'^package\s+([\w.]+)', multiLine: true)
          .firstMatch(activity.existsSync() ? activity.readAsStringSync() : '')
          ?.group(1) ??
      'com.kgmeister.folder_selector';
  activity
    ..createSync(recursive: true)
    ..writeAsStringSync(_mainActivity(package));
  stdout.writeln('  wrote ${activity.path}');
}

String _mainActivity(String package) => '''
package $package

import android.content.Intent
import android.os.Environment
import android.provider.DocumentsContract
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "folder_selector/actions")
            .setMethodCallHandler { call, result ->
                when (call.method) {
                    "openFolder" -> {
                        val path = call.argument<String>("path")
                        if (path == null) {
                            result.error("NO_PATH", "Missing path", null)
                        } else {
                            result.success(openFolder(path))
                        }
                    }
                    else -> result.notImplemented()
                }
            }
    }

    /** Turns /storage/emulated/0/a/b into the document id "primary:a/b". */
    private fun documentIdFor(path: String): String {
        val primary = Environment.getExternalStorageDirectory().absolutePath.trimEnd('/')
        if (path == primary || path.startsWith("\$primary/")) {
            return "primary:" + path.removePrefix(primary).trimStart('/')
        }
        val rest = path.removePrefix("/storage/").trimStart('/')
        val volume = rest.substringBefore('/')
        val inner = if (rest.contains('/')) rest.substringAfter('/') else ""
        return "\$volume:\$inner"
    }

    private fun openFolder(path: String): Boolean {
        val uri = DocumentsContract.buildDocumentUri(
            "com.android.externalstorage.documents", documentIdFor(path)
        )
        val types = listOf(DocumentsContract.Document.MIME_TYPE_DIR, "resource/folder")
        for (type in types) {
            val intent = Intent(Intent.ACTION_VIEW).apply {
                setDataAndType(uri, type)
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            try {
                startActivity(intent)
                return true
            } catch (e: Exception) {
                // Try the next type.
            }
        }
        return false
    }
}
''';

void _patchWindows() {
  _edit('windows/runner/main.cpp',
      (s) => s.replaceAll('L"folder_selector"', 'L"$_title"'));
  _edit('windows/runner/Runner.rc', (s) {
    return s
        .replaceAll('"FileDescription", "folder_selector"',
            '"FileDescription", "$_title"')
        .replaceAll(
            '"ProductName", "folder_selector"', '"ProductName", "$_title"');
  });
}

void _patchLinux() {
  for (final path in ['linux/runner/my_application.cc', 'linux/my_application.cc']) {
    _edit(path, (s) => s.replaceAll('"folder_selector"', '"$_title"'));
  }
}
