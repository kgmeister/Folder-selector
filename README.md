<p align="center">
  <img src="assets/icon/logo.png" width="140" alt="Folder Selector fox logo">
</p>

<h1 align="center">Folder Selector</h1>

<p align="center">Can't decide what to watch, read, edit or listen to next? Point the fox at a folder and it digs up a random subfolder for you.</p>

## Features

- **Pick a parent folder**, then tap **Pick a random folder**.
- Three ways to choose how deep to dig:
  - **Random**: a random depth from 1 to a maximum you set (or *no limit*). Every depth that exists is equally likely, then a random folder at that depth is chosen.
  - **Fixed**: always exactly *N* levels below the parent (1 = direct subfolders).
  - **Even odds**: every folder down to the max depth has exactly the same chance.
- **Open** the result in Explorer / Files, or **copy its path**.
- Optional **hidden folders** (names starting with `.`). Recycle-bin and system folders are always skipped; symlinks and junctions are never followed, so loops are impossible.
- **Recent picks** history, and your settings are remembered.
- Light and dark themes. Folder scanning runs in the background, so the UI stays smooth on big trees.
- **Version shown in the title bar**, and an **update button** (top right) that checks GitHub for the latest release, shows your installed and latest version side by side, and installs the update if you confirm (Android and Windows; on Linux it opens the download page).

## Download

Published versions are on the **[Releases](../../releases)** page:

| Platform | File |
| --- | --- |
| Android | `folder-selector-android.apk` |
| Windows | `folder-selector-windows.zip` (unzip anywhere, run `folder_selector.exe`) |
| Linux | `folder-selector-linux.tar.gz` |

Every push to `main` also builds these; you'll find them under the run in the **Actions** tab.

## Versions and releases

The version lives in `pubspec.yaml` (`version: 1.0.0+1`). To publish a new one:

1. Change `version:` in `pubspec.yaml`, e.g. to `1.0.1`, and commit.
2. Tag and push:
   ```bash
   git tag v1.0.1
   git push origin main v1.0.1
   ```

GitHub Actions builds every platform and publishes a release with the files attached. The in-app update button compares against that latest release. The build number (shown as "build N") is the CI run number, so it always goes up.

## Android signing

For updates to install over an existing copy, every APK has to be signed with the **same key**. The key is never stored in the repo; GitHub Actions reads it from two repository secrets:

| Secret | Value |
| --- | --- |
| `ANDROID_KEYSTORE_BASE64` | the keystore file, base64-encoded |
| `ANDROID_KEYSTORE_PASSWORD` | its password (store and key use the same one; alias `upload`) |

Add them under **Settings → Secrets and variables → Actions**. Without them, builds fall back to a throwaway debug key (with a warning in the run).

## Android notes

- On first use the app asks for **"All files access"** (Android 11+), which it needs to look inside folders on shared storage. On Android 10 and older it's the normal storage permission.
- When updating, Android may ask you to allow Folder Selector to **install unknown apps**.
- If the system folder picker won't let you choose a folder (some phones hide the Downloads root), use **Type a path**, e.g. `/storage/emulated/0/Movies`.

## Running from source

The repo is self-contained: the `android/`, `windows/` and `linux/` folders are committed. (On the very first push, GitHub Actions generates them and commits them back, so run `git pull` once after that.) You need the [Flutter SDK](https://docs.flutter.dev/get-started/install); for Windows desktop also Visual Studio with the "Desktop development with C++" workload, and Developer Mode turned on.

```bash
flutter run -d windows      # or plug in a phone and: flutter run
flutter test
```

`tool/prepare.sh` regenerates the platform folders if you ever delete them. After changing `tool/patch_platforms.dart` (the app name, Android permissions, signing setup and native "open folder" code), run `dart run tool/patch_platforms.dart`.

## Project layout

```
lib/main.dart             app + theme
lib/home_page.dart        the UI
lib/picker.dart           random-folder logic (pure Dart, tested)
lib/platform_actions.dart folder picker, permissions, open-in-file-manager
lib/updater.dart          version info, GitHub release check, download & install
test/                     tests for the picking modes and version comparison
tool/prepare.sh           (re)generates platform folders and icons
tool/ci_version.sh        sets the version and build number in CI
tool/patch_platforms.dart customises the generated platform files
android/ windows/ linux/  platform projects (generated once, committed)
assets/icon/              fox logo (SVG source + PNGs)
.github/workflows/        CI build for Android, Windows and Linux
```
