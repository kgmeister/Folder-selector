import 'dart:collection';
import 'dart:io';
import 'dart:isolate';
import 'dart:math';

import 'package:path/path.dart' as p;

/// How the depth of the picked folder is decided.
enum PickMode {
  /// A depth between 1 and the maximum is chosen at random (every depth that
  /// exists is equally likely), then a random folder at that depth.
  randomDepth,

  /// Always exactly N levels below the parent folder.
  fixedDepth,

  /// Every folder down to the maximum depth has the same chance.
  uniform,
}

class PickOptions {
  const PickOptions({
    required this.root,
    required this.mode,
    required this.depth,
    this.includeHidden = false,
    this.seed,
  });

  final String root;
  final PickMode mode;

  /// The exact depth for [PickMode.fixedDepth], otherwise the maximum depth.
  /// 0 means "no limit".
  final int depth;
  final bool includeHidden;

  /// Optional seed, used by tests for repeatable results.
  final int? seed;
}

class PickResult {
  const PickResult({
    required this.root,
    required this.segments,
    required this.foldersScanned,
    this.candidates,
    this.partial = false,
  });

  final String root;

  /// Folder names from the parent folder down to the picked folder.
  final List<String> segments;
  final int foldersScanned;

  /// Number of folders that were in the draw (only known in uniform mode).
  final int? candidates;

  /// True when a uniform scan stopped early because the tree was huge.
  final bool partial;

  String get path => p.joinAll([root, ...segments]);
  String get name => segments.last;
  int get depth => segments.length;
}

class PickOutcome {
  const PickOutcome.success(PickResult this.result) : error = null;
  const PickOutcome.failure(String this.error) : result = null;

  final PickResult? result;
  final String? error;
}

/// Runs the pick on a background isolate so the UI never stutters.
Future<PickOutcome> pickInBackground(PickOptions options) =>
    Isolate.run(() => pickFolder(options));

PickOutcome pickFolder(PickOptions options) {
  try {
    return FolderPicker(options).pick();
  } catch (e) {
    return PickOutcome.failure('Something went wrong: $e');
  }
}

class FolderPicker {
  FolderPicker(this.options) : _rng = Random(options.seed);

  /// Depth used when the user chooses "no limit".
  static const int unlimitedDepth = 256;

  /// Safety valve for the uniform scan on enormous trees.
  static const int uniformScanLimit = 300000;

  static const Set<String> _alwaysSkip = {
    r'$RECYCLE.BIN',
    r'$Recycle.Bin',
    'System Volume Information',
    'lost+found',
  };

  final PickOptions options;
  final Random _rng;
  final Map<String, List<String>> _cache = {};
  int _scanned = 0;

  PickOutcome pick() {
    if (!Directory(options.root).existsSync()) {
      return PickOutcome.failure(
          'The parent folder no longer exists:\n${options.root}');
    }
    return switch (options.mode) {
      PickMode.fixedDepth => _fixed(max(1, options.depth)),
      PickMode.randomDepth => _randomDepth(),
      PickMode.uniform => _uniform(),
    };
  }

  int get _maxDepth => options.depth <= 0 ? unlimitedDepth : options.depth;

  PickOutcome _success(List<String> segments,
          {int? candidates, bool partial = false}) =>
      PickOutcome.success(PickResult(
        root: options.root,
        segments: segments,
        foldersScanned: _scanned,
        candidates: candidates,
        partial: partial,
      ));

  static const _noSubfolders = 'This folder has no subfolders to pick from.';

  PickOutcome _fixed(int depth) {
    final segments = _findAtDepth(options.root, depth);
    if (segments != null) return _success(segments);
    return PickOutcome.failure(depth == 1
        ? _noSubfolders
        : 'There are no folders $depth levels deep in here. '
            'Try a smaller depth.');
  }

  PickOutcome _randomDepth() {
    // Draw a depth from 1..limit. If nothing exists at that depth, nothing
    // exists deeper either, so shrink the range and draw again. The end result
    // is an even chance for every depth that actually exists.
    var limit = _maxDepth;
    while (limit >= 1) {
      final depth = 1 + _rng.nextInt(limit);
      final segments = _findAtDepth(options.root, depth);
      if (segments != null) return _success(segments);
      limit = depth - 1;
    }
    return const PickOutcome.failure(_noSubfolders);
  }

  PickOutcome _uniform() {
    // Breadth-first scan with reservoir sampling: every folder seen has the
    // same chance of being the one kept, without storing them all.
    final maxDepth = _maxDepth;
    final queue = Queue<(String, List<String>)>()..add((options.root, const []));
    List<String>? chosen;
    var seen = 0;
    var partial = false;
    while (queue.isNotEmpty) {
      final (dir, segments) = queue.removeFirst();
      for (final name in _list(dir)) {
        final childSegments = [...segments, name];
        seen++;
        if (_rng.nextInt(seen) == 0) chosen = childSegments;
        if (childSegments.length < maxDepth) {
          queue.add((p.join(dir, name), childSegments));
        }
      }
      if (_scanned >= uniformScanLimit) {
        partial = queue.isNotEmpty;
        break;
      }
    }
    if (chosen == null) return const PickOutcome.failure(_noSubfolders);
    return _success(chosen, candidates: seen, partial: partial);
  }

  /// Random depth-first walk that backtracks out of branches that are too
  /// shallow. Returns the folder names leading to the pick, or null.
  List<String>? _findAtDepth(String dir, int remaining) {
    final children = List<String>.of(_children(dir))..shuffle(_rng);
    for (final child in children) {
      if (remaining == 1) return [child];
      final deeper = _findAtDepth(p.join(dir, child), remaining - 1);
      if (deeper != null) return [child, ...deeper];
    }
    return null;
  }

  List<String> _children(String dir) =>
      _cache[dir] ??= _list(dir);

  List<String> _list(String dir) {
    final names = <String>[];
    try {
      // followLinks: false keeps symlinks and junctions out, so loops are
      // impossible.
      for (final entity in Directory(dir).listSync(followLinks: false)) {
        if (entity is! Directory) continue;
        final name = p.basename(entity.path);
        if (_alwaysSkip.contains(name)) continue;
        if (!options.includeHidden && name.startsWith('.')) continue;
        names.add(name);
      }
    } on FileSystemException {
      // Folders we are not allowed to read count as empty.
    }
    _scanned++;
    names.sort(); // Stable order so seeded picks are repeatable.
    return names;
  }
}
