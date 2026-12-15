import 'package:flutter_test/flutter_test.dart';
import 'package:folder_selector/updater.dart';

void main() {
  test('normalizeVersion strips prefix, build and pre-release parts', () {
    expect(normalizeVersion('v1.2.3'), '1.2.3');
    expect(normalizeVersion('1.2.3+45'), '1.2.3');
    expect(normalizeVersion(' V2.0.0-beta.1 '), '2.0.0');
  });

  test('compareVersions orders numerically, not alphabetically', () {
    expect(compareVersions('1.10.0', '1.9.9'), greaterThan(0));
    expect(compareVersions('v1.0.0', '1.0.0'), 0);
    expect(compareVersions('1.0', '1.0.0'), 0);
    expect(compareVersions('1.0.0', '1.0.1'), lessThan(0));
    expect(compareVersions('2.0.0', '10.0.0'), lessThan(0));
  });
}
