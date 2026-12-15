import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:open_filex/open_filex.dart';
import 'package:package_info_plus/package_info_plus.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';

/// The GitHub repository that releases are published to.
const githubRepo = 'kgmeister/Folder-selector';
const releasesPage = 'https://github.com/$githubRepo/releases/latest';

class AppVersion {
  const AppVersion(this.version, this.build);

  final String version;
  final String build;

  String get short => 'v$version';
  String get full => build.isEmpty ? 'v$version' : 'v$version (build $build)';
}

Future<AppVersion> loadAppVersion() async {
  final info = await PackageInfo.fromPlatform();
  return AppVersion(info.version, info.buildNumber);
}

class UpdateException implements Exception {
  const UpdateException(this.message);
  final String message;

  @override
  String toString() => message;
}

class ReleaseAsset {
  const ReleaseAsset(this.name, this.url, this.size);
  final String name;
  final String url;
  final int size;
}

class ReleaseInfo {
  const ReleaseInfo({
    required this.tag,
    required this.notes,
    required this.pageUrl,
    required this.assets,
  });

  final String tag;
  final String notes;
  final String pageUrl;
  final List<ReleaseAsset> assets;

  String get version => normalizeVersion(tag);

  /// The download that matches the platform the app is running on.
  ReleaseAsset? get assetForThisPlatform {
    bool Function(String) match;
    if (Platform.isAndroid) {
      match = (n) => n.endsWith('.apk');
    } else if (Platform.isWindows) {
      match = (n) => n.contains('windows') && n.endsWith('.zip');
    } else if (Platform.isLinux) {
      match = (n) => n.contains('linux') && n.endsWith('.tar.gz');
    } else {
      return null;
    }
    for (final asset in assets) {
      if (match(asset.name.toLowerCase())) return asset;
    }
    return null;
  }
}

/// "v1.2.3+4" -> "1.2.3"
String normalizeVersion(String v) {
  var s = v.trim();
  if (s.startsWith('v') || s.startsWith('V')) s = s.substring(1);
  return s.split('+').first.split('-').first;
}

/// Compares two versions like "1.10.0" and "1.9.2".
/// Negative if [a] is older, 0 if equal, positive if [a] is newer.
int compareVersions(String a, String b) {
  List<int> parts(String v) => normalizeVersion(v)
      .split('.')
      .map((x) => int.tryParse(x) ?? 0)
      .toList();
  final pa = parts(a), pb = parts(b);
  for (var i = 0; i < 3; i++) {
    final x = i < pa.length ? pa[i] : 0;
    final y = i < pb.length ? pb[i] : 0;
    if (x != y) return x.compareTo(y);
  }
  return 0;
}

/// Asks GitHub for the latest published release.
/// Returns null if the repository has no releases yet.
Future<ReleaseInfo?> fetchLatestRelease() async {
  final client = HttpClient()..connectionTimeout = const Duration(seconds: 15);
  try {
    final request = await client.getUrl(
        Uri.parse('https://api.github.com/repos/$githubRepo/releases/latest'));
    request.headers
      ..set(HttpHeaders.userAgentHeader, 'folder-selector-app')
      ..set(HttpHeaders.acceptHeader, 'application/vnd.github+json');
    final response =
        await request.close().timeout(const Duration(seconds: 20));
    final body = await response.transform(utf8.decoder).join();
    if (response.statusCode == 404) return null;
    if (response.statusCode == 403 || response.statusCode == 429) {
      throw const UpdateException(
          'GitHub is rate-limiting requests right now. Try again in a while.');
    }
    if (response.statusCode != 200) {
      throw UpdateException('GitHub answered with error ${response.statusCode}.');
    }
    final json = jsonDecode(body) as Map<String, dynamic>;
    final assets = <ReleaseAsset>[
      for (final a in (json['assets'] as List? ?? const []))
        if (a is Map<String, dynamic>)
          ReleaseAsset(
            a['name'] as String? ?? '',
            a['browser_download_url'] as String? ?? '',
            (a['size'] as num?)?.toInt() ?? 0,
          ),
    ];
    return ReleaseInfo(
      tag: json['tag_name'] as String? ?? '',
      notes: (json['body'] as String? ?? '').trim(),
      pageUrl: json['html_url'] as String? ?? releasesPage,
      assets: assets,
    );
  } on SocketException {
    throw const UpdateException(
        "Couldn't reach GitHub. Check your internet connection.");
  } on TimeoutException {
    throw const UpdateException('GitHub took too long to answer.');
  } on HandshakeException {
    throw const UpdateException("Couldn't open a secure connection to GitHub.");
  } finally {
    client.close();
  }
}

/// Downloads [asset] to a temporary folder, reporting progress from 0 to 1
/// (or null when the size is unknown).
Future<File> downloadAsset(
    ReleaseAsset asset, void Function(double? progress) onProgress) async {
  final dir = Directory(
      p.join((await getTemporaryDirectory()).path, 'folder_selector_update'));
  if (!dir.existsSync()) dir.createSync(recursive: true);
  final file = File(p.join(dir.path, asset.name));

  final client = HttpClient()..connectionTimeout = const Duration(seconds: 20);
  try {
    final request = await client.getUrl(Uri.parse(asset.url));
    request.headers.set(HttpHeaders.userAgentHeader, 'folder-selector-app');
    final response = await request.close();
    if (response.statusCode != 200) {
      throw UpdateException('Download failed (error ${response.statusCode}).');
    }
    final total =
        response.contentLength > 0 ? response.contentLength : asset.size;
    final sink = file.openWrite();
    var received = 0;
    try {
      await for (final chunk in response) {
        sink.add(chunk);
        received += chunk.length;
        onProgress(total > 0 ? received / total : null);
      }
    } finally {
      await sink.close();
    }
    return file;
  } on SocketException {
    throw const UpdateException('The download was interrupted.');
  } finally {
    client.close();
  }
}

/// Installs a downloaded update.
///
/// * Android: hands the APK to the system installer.
/// * Windows: a small PowerShell script waits for the app to close, unpacks
///   the new version over the old one and starts it again. The app then
///   exits.
///
/// Returns normally if the installer was started; throws [UpdateException]
/// otherwise.
Future<void> installUpdate(File file, ReleaseInfo release) async {
  if (Platform.isAndroid) {
    final result = await OpenFilex.open(file.path,
        type: 'application/vnd.android.package-archive');
    if (result.type != ResultType.done) {
      throw UpdateException(
          "Android couldn't start the installer: ${result.message}\n\n"
          'If asked, allow Folder Selector to "install unknown apps", then '
          'try again.');
    }
    return;
  }

  if (Platform.isWindows) {
    final exe = Platform.resolvedExecutable;
    final installDir = File(exe).parent.path;
    String q(String s) => "'${s.replaceAll("'", "''")}'";
    final script = File(p.join(file.parent.path, 'apply_update.ps1'));
    script.writeAsStringSync('''
\$ErrorActionPreference = 'Stop'
try { Wait-Process -Id $pid -Timeout 30 -ErrorAction SilentlyContinue } catch {}
Start-Sleep -Milliseconds 700
try {
  Expand-Archive -LiteralPath ${q(file.path)} -DestinationPath ${q(installDir)} -Force
  Start-Process -FilePath ${q(exe)}
} catch {
  Start-Process ${q(release.pageUrl)}
}
''');
    await Process.start(
      'powershell.exe',
      [
        '-NoProfile',
        '-ExecutionPolicy',
        'Bypass',
        '-WindowStyle',
        'Hidden',
        '-File',
        script.path,
      ],
      mode: ProcessStartMode.detached,
    );
    exit(0);
  }

  throw const UpdateException(
      'Automatic install is not available on this platform.');
}
