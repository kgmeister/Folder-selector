import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:folder_selector/picker.dart';
import 'package:path/path.dart' as p;

void main() {
  late Directory root;

  // root/
  //   a/  a1/  a1x/
  //       a2/
  //   b/
  //   .hidden/  h1/
  setUp(() {
    root = Directory.systemTemp.createTempSync('folder_selector_test');
    for (final rel in ['a/a1/a1x', 'a/a2', 'b', '.hidden/h1']) {
      Directory(p.joinAll([root.path, ...rel.split('/')]))
          .createSync(recursive: true);
    }
    File(p.join(root.path, 'a', 'file.txt')).writeAsStringSync('not a folder');
  });

  tearDown(() => root.deleteSync(recursive: true));

  Set<String> collect(PickMode mode, int depth,
      {bool hidden = false, int runs = 300}) {
    final found = <String>{};
    for (var seed = 0; seed < runs; seed++) {
      final outcome = pickFolder(PickOptions(
        root: root.path,
        mode: mode,
        depth: depth,
        includeHidden: hidden,
        seed: seed,
      ));
      expect(outcome.error, isNull);
      found.add(outcome.result!.segments.join('/'));
    }
    return found;
  }

  test('fixed depth 1 returns direct, visible subfolders', () {
    expect(collect(PickMode.fixedDepth, 1), {'a', 'b'});
  });

  test('fixed depth 3 finds the only deep folder', () {
    expect(collect(PickMode.fixedDepth, 3), {'a/a1/a1x'});
  });

  test('fixed depth deeper than the tree fails nicely', () {
    final outcome = pickFolder(PickOptions(
        root: root.path, mode: PickMode.fixedDepth, depth: 4));
    expect(outcome.result, isNull);
    expect(outcome.error, contains('4 levels'));
  });

  test('hidden folders are included only when asked', () {
    expect(collect(PickMode.fixedDepth, 2, hidden: true),
        {'a/a1', 'a/a2', '.hidden/h1'});
  });

  test('random depth with no limit reaches every existing depth', () {
    final depths = collect(PickMode.randomDepth, 0)
        .map((s) => s.split('/').length)
        .toSet();
    expect(depths, {1, 2, 3});
  });

  test('random depth respects the maximum', () {
    expect(collect(PickMode.randomDepth, 2), {'a', 'b', 'a/a1', 'a/a2'});
  });

  test('uniform mode can return every folder', () {
    expect(collect(PickMode.uniform, 0),
        {'a', 'b', 'a/a1', 'a/a2', 'a/a1/a1x'});
  });

  test('result path is root plus segments', () {
    final r = pickFolder(PickOptions(
            root: root.path, mode: PickMode.fixedDepth, depth: 3))
        .result!;
    expect(r.path, p.join(root.path, 'a', 'a1', 'a1x'));
    expect(r.name, 'a1x');
    expect(r.depth, 3);
  });

  test('empty folder and missing folder give errors', () {
    final empty = Directory(p.join(root.path, 'b'));
    expect(
        pickFolder(PickOptions(
                root: empty.path, mode: PickMode.randomDepth, depth: 0))
            .error,
        isNotNull);
    expect(
        pickFolder(PickOptions(
                root: p.join(root.path, 'nope'),
                mode: PickMode.uniform,
                depth: 0))
            .error,
        contains('no longer exists'));
  });
}
