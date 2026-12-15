#!/usr/bin/env bash
# Generates the platform folders (android/, windows/, linux/), applies the
# app's customisations and creates the launcher icons.
# Usage: bash tool/prepare.sh            (from the repo root)
set -euo pipefail
cd "$(dirname "$0")/.."

flutter create --platforms=android,windows,linux \
  --org com.kgmeister --project-name folder_selector .

# flutter create adds a counter-app test that doesn't apply to this app.
rm -f test/widget_test.dart

flutter pub get
dart run tool/patch_platforms.dart
dart run flutter_launcher_icons
