import 'dart:io';

import 'package:flutter/material.dart';
import 'package:path/path.dart' as p;
import 'package:shared_preferences/shared_preferences.dart';

import 'picker.dart';
import 'platform_actions.dart';
import 'updater.dart';

class HomePage extends StatefulWidget {
  const HomePage({super.key});

  @override
  State<HomePage> createState() => _HomePageState();
}

class _HomePageState extends State<HomePage>
    with SingleTickerProviderStateMixin {
  /// Slider position that means "no depth limit".
  static const int _unlimited = 16;
  static const int _maxFixedDepth = 15;
  static const int _historyLength = 25;

  SharedPreferences? _prefs;
  String? _root;
  PickMode _mode = PickMode.randomDepth;
  int _fixedDepth = 1;
  int _maxDepth = 3;
  bool _includeHidden = false;
  bool _busy = false;
  PickResult? _result;
  String? _error;
  int _pickCount = 0;
  List<String> _history = [];
  AppVersion? _version;
  bool _checkingUpdate = false;

  late final AnimationController _spin = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 650),
  );

  @override
  void initState() {
    super.initState();
    _load();
    loadAppVersion().then((v) {
      if (mounted) setState(() => _version = v);
    }).catchError((Object _) {});
  }

  @override
  void dispose() {
    _spin.dispose();
    super.dispose();
  }

  // ---------------------------------------------------------------- settings

  Future<void> _load() async {
    final prefs = await SharedPreferences.getInstance();
    final modeIndex = prefs.getInt('mode') ?? 0;
    setState(() {
      _prefs = prefs;
      _root = prefs.getString('root');
      _mode = PickMode.values[modeIndex.clamp(0, PickMode.values.length - 1).toInt()];
      _fixedDepth = (prefs.getInt('fixedDepth') ?? 1).clamp(1, _maxFixedDepth).toInt();
      _maxDepth = (prefs.getInt('maxDepth') ?? 3).clamp(1, _unlimited).toInt();
      _includeHidden = prefs.getBool('includeHidden') ?? false;
      _history = prefs.getStringList('history') ?? [];
    });
  }

  void _save() {
    final prefs = _prefs;
    if (prefs == null) return;
    final root = _root;
    if (root == null) {
      prefs.remove('root');
    } else {
      prefs.setString('root', root);
    }
    prefs.setInt('mode', _mode.index);
    prefs.setInt('fixedDepth', _fixedDepth);
    prefs.setInt('maxDepth', _maxDepth);
    prefs.setBool('includeHidden', _includeHidden);
    prefs.setStringList('history', _history);
  }

  // ----------------------------------------------------------------- actions

  void _snack(String message) {
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(message)));
  }

  void _setRoot(String path) {
    setState(() {
      _root = path;
      _result = null;
      _error = null;
    });
    _save();
  }

  Future<void> _chooseRoot() async {
    if (!await ensureStorageAccess(context)) return;
    final dir = await chooseDirectory();
    if (!mounted || dir == null) return;
    if (dir.isEmpty || dir == '/') {
      _snack("Couldn't read that location. Pick another folder or type the path.");
      return;
    }
    _setRoot(dir);
  }

  Future<void> _typeRoot() async {
    final controller = TextEditingController(text: _root ?? '');
    final path = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Parent folder path'),
        content: TextField(
          controller: controller,
          autofocus: true,
          decoration: const InputDecoration(
            hintText: r'e.g. D:\Photos or /storage/emulated/0/DCIM',
            border: OutlineInputBorder(),
          ),
          onSubmitted: (v) => Navigator.pop(ctx, v),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, controller.text),
            child: const Text('Use this folder'),
          ),
        ],
      ),
    );
    if (!mounted || path == null) return;
    final trimmed = path.trim();
    if (trimmed.isEmpty) return;
    if (!await ensureStorageAccess(context)) return;
    if (!mounted) return;
    if (!Directory(trimmed).existsSync()) {
      _snack("That folder doesn't exist (or can't be read).");
      return;
    }
    _setRoot(trimmed);
  }

  Future<void> _pick() async {
    if (_busy) return;
    final root = _root;
    if (root == null) {
      await _chooseRoot();
      return;
    }
    if (!await ensureStorageAccess(context)) return;
    if (!mounted) return;

    setState(() {
      _busy = true;
      _error = null;
    });
    _spin.repeat();

    final options = PickOptions(
      root: root,
      mode: _mode,
      depth: _mode == PickMode.fixedDepth
          ? _fixedDepth
          : (_maxDepth >= _unlimited ? 0 : _maxDepth),
      includeHidden: _includeHidden,
    );

    final stopwatch = Stopwatch()..start();
    PickOutcome outcome;
    try {
      outcome = await pickInBackground(options);
    } catch (e) {
      outcome = PickOutcome.failure('Something went wrong: $e');
    }
    // A short minimum spin so the dice feel like dice.
    final remaining = 450 - stopwatch.elapsedMilliseconds;
    if (remaining > 0) {
      await Future<void>.delayed(Duration(milliseconds: remaining));
    }
    if (!mounted) return;

    _spin
      ..stop()
      ..reset();
    setState(() {
      _busy = false;
      _pickCount++;
      final result = outcome.result;
      if (result != null) {
        _result = result;
        _history
          ..remove(result.path)
          ..insert(0, result.path);
        if (_history.length > _historyLength) {
          _history = _history.sublist(0, _historyLength);
        }
      } else {
        _result = null;
        _error = outcome.error;
      }
    });
    _save();
  }

  Future<void> _open(String path) async {
    final ok = await openFolder(path);
    if (!mounted || ok) return;
    await copyToClipboard(path);
    if (!mounted) return;
    _snack("Couldn't open a file manager, so the path was copied instead.");
  }

  Future<void> _copy(String path) async {
    await copyToClipboard(path);
    if (!mounted) return;
    _snack('Path copied');
  }

  // ----------------------------------------------------------------- updates

  Future<void> _checkForUpdates() async {
    setState(() => _checkingUpdate = true);
    final version = _version ?? await loadAppVersion();
    ReleaseInfo? release;
    String? error;
    try {
      release = await fetchLatestRelease();
    } catch (e) {
      error = '$e';
    }
    if (!mounted) return;
    setState(() {
      _checkingUpdate = false;
      _version = version;
    });

    if (error != null || release == null) {
      await _showInfoDialog(
        icon: error != null ? Icons.cloud_off : Icons.info_outline,
        title: error != null ? "Couldn't check for updates" : 'No releases yet',
        installed: version,
        message: error ??
            'No version has been published on GitHub yet, so there is '
                'nothing to update to.',
      );
      return;
    }

    final rel = release;
    final newer = compareVersions(rel.version, version.version) > 0;
    if (!newer) {
      await _showInfoDialog(
        icon: Icons.verified_outlined,
        title: "You're up to date",
        installed: version,
        latest: release,
      );
      return;
    }

    final asset = rel.assetForThisPlatform;
    final canInstall = asset != null && (Platform.isAndroid || Platform.isWindows);
    if (!mounted) return;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        icon: const Icon(Icons.system_update),
        title: const Text('Update available'),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              _versionRows(version, rel),
              if (rel.notes.isNotEmpty) ...[
                const SizedBox(height: 16),
                Text("What's new",
                    style: Theme.of(ctx).textTheme.titleSmall),
                const SizedBox(height: 4),
                Text(rel.notes,
                    style: Theme.of(ctx).textTheme.bodySmall),
              ],
              const SizedBox(height: 16),
              Text(
                canInstall
                    ? 'Do you want to download and install it now?'
                    : 'Do you want to open the download page?',
              ),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('Not now'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: Text(canInstall ? 'Update' : 'Open download page'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;

    if (!canInstall) {
      if (!await openUrl(rel.pageUrl) && mounted) {
        _snack('Open ${rel.pageUrl} in your browser.');
      }
      return;
    }
    await _downloadAndInstall(asset!, rel);
  }

  Future<void> _downloadAndInstall(ReleaseAsset asset, ReleaseInfo release) async {
    final progress = ValueNotifier<double?>(null);
    showDialog<void>(
      context: context,
      barrierDismissible: false,
      builder: (ctx) => PopScope(
        canPop: false,
        child: AlertDialog(
          title: Text('Downloading ${release.tag}'),
          content: ValueListenableBuilder<double?>(
            valueListenable: progress,
            builder: (_, value, __) => Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                LinearProgressIndicator(value: value),
                const SizedBox(height: 12),
                Text(value == null ? 'Starting…' : '${(value * 100).round()}%'),
              ],
            ),
          ),
        ),
      ),
    );

    var dialogOpen = true;
    void closeProgress() {
      if (dialogOpen && mounted) {
        dialogOpen = false;
        Navigator.of(context, rootNavigator: true).pop();
      }
    }

    String? error;
    try {
      final file = await downloadAsset(asset, (v) => progress.value = v);
      closeProgress();
      await installUpdate(file, release);
    } catch (e) {
      closeProgress();
      error = '$e';
    }
    if (error != null && mounted) {
      await _showInfoDialog(
        icon: Icons.error_outline,
        title: 'Update failed',
        message: error,
        latest: release,
        offerDownloadPage: true,
      );
    }
  }

  Widget _versionRows(AppVersion installed, ReleaseInfo? latest) {
    final theme = Theme.of(context);
    Widget row(String label, String value, {bool bold = false}) => Padding(
          padding: const EdgeInsets.symmetric(vertical: 2),
          child: Row(
            children: [
              SizedBox(
                width: 90,
                child: Text(label,
                    style: theme.textTheme.bodyMedium?.copyWith(
                        color: theme.colorScheme.onSurfaceVariant)),
              ),
              Expanded(
                child: Text(value,
                    style: theme.textTheme.bodyMedium?.copyWith(
                        fontWeight: bold ? FontWeight.w700 : null)),
              ),
            ],
          ),
        );
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        row('Installed', installed.full),
        if (latest != null) row('Latest', 'v${latest.version}', bold: true),
      ],
    );
  }

  Future<void> _showInfoDialog({
    required IconData icon,
    required String title,
    AppVersion? installed,
    ReleaseInfo? latest,
    String? message,
    bool offerDownloadPage = false,
  }) {
    return showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        icon: Icon(icon),
        title: Text(title),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            if (installed != null || latest != null)
              _versionRows(installed ?? _version ?? const AppVersion('?', ''),
                  latest),
            if (message != null) ...[
              const SizedBox(height: 12),
              Text(message),
            ],
          ],
        ),
        actions: [
          if (offerDownloadPage && latest != null)
            TextButton(
              onPressed: () {
                Navigator.pop(ctx);
                openUrl(latest.pageUrl);
              },
              child: const Text('Open download page'),
            ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('OK'),
          ),
        ],
      ),
    );
  }

  // ---------------------------------------------------------------------- UI

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        titleSpacing: 16,
        title: Row(
          children: [
            ClipRRect(
              borderRadius: BorderRadius.circular(8),
              child: Image.asset('assets/icon/logo.png', width: 34, height: 34),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Text('Folder Selector'),
                  if (_version != null)
                    Text(
                      _version!.full,
                      style: Theme.of(context).textTheme.labelSmall?.copyWith(
                          color: Theme.of(context)
                              .colorScheme
                              .onSurfaceVariant),
                    ),
                ],
              ),
            ),
          ],
        ),
        actions: [
          IconButton(
            tooltip: 'Check for updates',
            onPressed: _checkingUpdate ? null : _checkForUpdates,
            icon: _checkingUpdate
                ? const SizedBox(
                    width: 20,
                    height: 20,
                    child: CircularProgressIndicator(strokeWidth: 2.5),
                  )
                : const Icon(Icons.system_update_alt),
          ),
          const SizedBox(width: 8),
        ],
      ),
      body: _prefs == null
          ? const Center(child: CircularProgressIndicator())
          : Align(
              alignment: Alignment.topCenter,
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 680),
                child: ListView(
                  padding: const EdgeInsets.fromLTRB(16, 8, 16, 32),
                  children: [
                    _rootCard(),
                    const SizedBox(height: 12),
                    _depthCard(),
                    const SizedBox(height: 20),
                    _pickButton(),
                    const SizedBox(height: 20),
                    _resultArea(),
                    if (_history.isNotEmpty) ...[
                      const SizedBox(height: 24),
                      _historySection(),
                    ],
                  ],
                ),
              ),
            ),
    );
  }

  Widget _cardTitle(IconData icon, String text) {
    final theme = Theme.of(context);
    return Row(
      children: [
        Icon(icon, color: theme.colorScheme.primary),
        const SizedBox(width: 10),
        Text(text, style: theme.textTheme.titleMedium),
      ],
    );
  }

  Widget _rootCard() {
    final theme = Theme.of(context);
    final root = _root;
    return Card(
      elevation: 0,
      color: theme.colorScheme.surfaceContainerLow,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            _cardTitle(Icons.folder_special_outlined, 'Parent folder'),
            const SizedBox(height: 12),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: theme.colorScheme.surfaceContainerHighest,
                borderRadius: BorderRadius.circular(12),
              ),
              child: root == null
                  ? Text(
                      'No folder chosen yet',
                      style: theme.textTheme.bodyMedium?.copyWith(
                          color: theme.colorScheme.onSurfaceVariant),
                    )
                  : SelectableText(
                      root,
                      style: theme.textTheme.bodyMedium
                          ?.copyWith(fontFamily: 'monospace'),
                    ),
            ),
            const SizedBox(height: 12),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                FilledButton.tonalIcon(
                  onPressed: _busy ? null : _chooseRoot,
                  icon: const Icon(Icons.folder_open),
                  label: Text(root == null ? 'Choose folder' : 'Change folder'),
                ),
                OutlinedButton.icon(
                  onPressed: _busy ? null : _typeRoot,
                  icon: const Icon(Icons.edit_outlined),
                  label: const Text('Type a path'),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  String get _modeDescription => switch (_mode) {
        PickMode.randomDepth =>
          'Picks a random depth from 1 to the max (each depth that exists is '
              'equally likely), then a random folder at that depth.',
        PickMode.fixedDepth =>
          'Always lands exactly this many levels below the parent folder. '
              '1 means a direct subfolder.',
        PickMode.uniform =>
          'Scans every folder down to the max depth so each one has the same '
              'chance. Can be slower on huge folder trees.',
      };

  Widget _depthCard() {
    final theme = Theme.of(context);
    final fixed = _mode == PickMode.fixedDepth;
    final value = fixed ? _fixedDepth : _maxDepth;
    final valueLabel = !fixed && _maxDepth >= _unlimited ? 'No limit' : '$value';

    return Card(
      elevation: 0,
      color: theme.colorScheme.surfaceContainerLow,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            _cardTitle(Icons.account_tree_outlined, 'How deep?'),
            const SizedBox(height: 14),
            SizedBox(
              width: double.infinity,
              child: SegmentedButton<PickMode>(
                showSelectedIcon: false,
                segments: const [
                  ButtonSegment(
                    value: PickMode.randomDepth,
                    icon: Icon(Icons.casino_outlined),
                    label: Text('Random'),
                  ),
                  ButtonSegment(
                    value: PickMode.fixedDepth,
                    icon: Icon(Icons.straighten),
                    label: Text('Fixed'),
                  ),
                  ButtonSegment(
                    value: PickMode.uniform,
                    icon: Icon(Icons.balance),
                    label: Text('Even odds'),
                  ),
                ],
                selected: {_mode},
                onSelectionChanged: _busy
                    ? null
                    : (selection) {
                        setState(() => _mode = selection.first);
                        _save();
                      },
              ),
            ),
            const SizedBox(height: 10),
            Text(
              _modeDescription,
              style: theme.textTheme.bodySmall
                  ?.copyWith(color: theme.colorScheme.onSurfaceVariant),
            ),
            const SizedBox(height: 14),
            Row(
              children: [
                Text(fixed ? 'Depth' : 'Max depth',
                    style: theme.textTheme.bodyLarge),
                const Spacer(),
                Text(
                  valueLabel,
                  style: theme.textTheme.titleMedium
                      ?.copyWith(color: theme.colorScheme.primary),
                ),
              ],
            ),
            Slider(
              value: value.toDouble(),
              min: 1,
              max: (fixed ? _maxFixedDepth : _unlimited).toDouble(),
              divisions: (fixed ? _maxFixedDepth : _unlimited) - 1,
              label: valueLabel,
              onChanged: _busy
                  ? null
                  : (v) => setState(() {
                        if (fixed) {
                          _fixedDepth = v.round();
                        } else {
                          _maxDepth = v.round();
                        }
                      }),
              onChangeEnd: (_) => _save(),
            ),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('Include hidden folders'),
              subtitle: const Text('Folders whose names start with a dot'),
              value: _includeHidden,
              onChanged: _busy
                  ? null
                  : (v) {
                      setState(() => _includeHidden = v);
                      _save();
                    },
            ),
          ],
        ),
      ),
    );
  }

  Widget _pickButton() {
    return SizedBox(
      height: 64,
      width: double.infinity,
      child: FilledButton.icon(
        onPressed: _pick,
        style: FilledButton.styleFrom(
          shape:
              RoundedRectangleBorder(borderRadius: BorderRadius.circular(20)),
          textStyle:
              const TextStyle(fontSize: 18, fontWeight: FontWeight.w600),
        ),
        icon: RotationTransition(
          turns: _spin,
          child: const Icon(Icons.casino, size: 28),
        ),
        label: Text(_busy ? 'Digging…' : 'Pick a random folder'),
      ),
    );
  }

  Widget _resultArea() {
    final Widget child;
    final result = _result;
    final error = _error;
    if (result != null) {
      child = _resultCard(result);
    } else if (error != null) {
      child = _errorCard(error);
    } else {
      child = _placeholder();
    }
    return AnimatedSwitcher(
      duration: const Duration(milliseconds: 350),
      switchInCurve: Curves.easeOutCubic,
      transitionBuilder: (child, animation) => FadeTransition(
        opacity: animation,
        child: ScaleTransition(
          scale: Tween<double>(begin: 0.92, end: 1).animate(animation),
          child: child,
        ),
      ),
      child: KeyedSubtree(key: ValueKey(_pickCount), child: child),
    );
  }

  Widget _placeholder() {
    final theme = Theme.of(context);
    return Card(
      elevation: 0,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(16),
        side: BorderSide(color: theme.colorScheme.outlineVariant),
      ),
      child: Padding(
        padding: const EdgeInsets.all(20),
        child: Row(
          children: [
            Opacity(
              opacity: 0.85,
              child: ClipRRect(
                borderRadius: BorderRadius.circular(12),
                child:
                    Image.asset('assets/icon/logo.png', width: 56, height: 56),
              ),
            ),
            const SizedBox(width: 16),
            Expanded(
              child: Text(
                _root == null
                    ? 'Choose a parent folder, then tap the button. '
                        'The fox will dig up a folder for you.'
                    : 'Ready. Tap the button to dig up a random folder.',
                style: theme.textTheme.bodyMedium,
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _errorCard(String message) {
    final scheme = Theme.of(context).colorScheme;
    return Card(
      elevation: 0,
      color: scheme.errorContainer,
      child: Padding(
        padding: const EdgeInsets.all(20),
        child: Row(
          children: [
            Icon(Icons.search_off, color: scheme.onErrorContainer),
            const SizedBox(width: 16),
            Expanded(
              child: Text(message,
                  style: TextStyle(color: scheme.onErrorContainer)),
            ),
          ],
        ),
      ),
    );
  }

  Widget _resultCard(PickResult result) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final onColor = scheme.onPrimaryContainer;
    final rootName = p.basename(result.root).isEmpty
        ? result.root
        : p.basename(result.root);
    final crumbs = [rootName, ...result.segments];

    final details = StringBuffer('Depth ${result.depth}');
    final candidates = result.candidates;
    if (candidates != null) {
      details.write(' · 1 of $candidates folders');
      if (result.partial) details.write(' (scan stopped early, tree is huge)');
    } else {
      details.write(' · ${result.foldersScanned} folders checked');
    }

    return Card(
      elevation: 0,
      color: scheme.primaryContainer,
      child: Padding(
        padding: const EdgeInsets.all(20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(Icons.folder, color: onColor, size: 30),
                const SizedBox(width: 12),
                Expanded(
                  child: Text(
                    result.name,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: theme.textTheme.headlineSmall?.copyWith(
                      color: onColor,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 12),
            Wrap(
              crossAxisAlignment: WrapCrossAlignment.center,
              runSpacing: 4,
              children: [
                for (var i = 0; i < crumbs.length; i++) ...[
                  if (i > 0)
                    Icon(Icons.chevron_right,
                        size: 18, color: onColor.withAlpha(150)),
                  Text(
                    crumbs[i],
                    style: theme.textTheme.bodyMedium?.copyWith(
                      color: onColor,
                      fontWeight: i == crumbs.length - 1
                          ? FontWeight.w700
                          : FontWeight.normal,
                    ),
                  ),
                ],
              ],
            ),
            const SizedBox(height: 8),
            Text(
              details.toString(),
              style: theme.textTheme.bodySmall
                  ?.copyWith(color: onColor.withAlpha(190)),
            ),
            const SizedBox(height: 16),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                FilledButton.icon(
                  onPressed: () => _open(result.path),
                  icon: const Icon(Icons.open_in_new),
                  label: const Text('Open'),
                ),
                FilledButton.tonalIcon(
                  onPressed: () => _copy(result.path),
                  icon: const Icon(Icons.copy),
                  label: const Text('Copy path'),
                ),
                OutlinedButton.icon(
                  onPressed: _busy ? null : _pick,
                  icon: const Icon(Icons.refresh),
                  label: const Text('Again'),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  Widget _historySection() {
    final theme = Theme.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            Padding(
              padding: const EdgeInsets.only(left: 4),
              child: Text('Recent picks', style: theme.textTheme.titleMedium),
            ),
            const Spacer(),
            TextButton(
              onPressed: () {
                setState(() => _history = []);
                _save();
              },
              child: const Text('Clear'),
            ),
          ],
        ),
        Card(
          elevation: 0,
          color: theme.colorScheme.surfaceContainerLow,
          clipBehavior: Clip.antiAlias,
          child: Column(
            children: [
              for (final path in _history)
                ListTile(
                  leading: const Icon(Icons.history),
                  title: Text(p.basename(path),
                      maxLines: 1, overflow: TextOverflow.ellipsis),
                  subtitle: Text(p.dirname(path),
                      maxLines: 1, overflow: TextOverflow.ellipsis),
                  onTap: () => _open(path),
                  trailing: IconButton(
                    tooltip: 'Copy path',
                    icon: const Icon(Icons.copy, size: 20),
                    onPressed: () => _copy(path),
                  ),
                ),
            ],
          ),
        ),
      ],
    );
  }
}
