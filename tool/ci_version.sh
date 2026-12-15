#!/usr/bin/env bash
# Used by CI: works out the version to stamp on a build and exports
# VERSION_FLAGS for `flutter build`.
#   * version name: from pubspec.yaml, or from the tag when building a v* tag
#   * build number: the CI run number, so every build counts up (Android
#     needs this to install an update over an older version)
set -euo pipefail
RUN="${1:-1}"
NAME=$(grep -E '^version:' pubspec.yaml | sed -E 's/^version:[[:space:]]*([^+[:space:]]+).*/\1/')
if [[ "${GITHUB_REF:-}" == refs/tags/v* ]]; then
  TAG_VERSION="${GITHUB_REF_NAME#v}"
  if [ "$TAG_VERSION" != "$NAME" ]; then
    echo "::warning::Tag v$TAG_VERSION differs from pubspec.yaml version $NAME; using the tag."
  fi
  NAME="$TAG_VERSION"
fi
echo "Building version $NAME (build $RUN)"
echo "VERSION_FLAGS=--build-name=$NAME --build-number=$RUN" >> "${GITHUB_ENV:-/dev/stdout}"
