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

## Download

Every push to `main` builds the app in **GitHub Actions**. Open the **Actions** tab, pick the latest run and download the artifact:

| Platform | File |
| --- | --- |
| Android | `folder-selector-android.apk` |
| Windows | `folder-selector-windows.zip` (unzip, run `folder_selector.exe`) |
| Linux | `folder-selector-linux.tar.gz` |

To publish a proper release with those files attached, push a version tag:

```bash
git tag v1.0.0
git push origin v1.0.0
```

### Android notes

- On first use the app asks for **"All files access"** (Android 11+). This is needed to look inside folders on shared storage. On Android 10 and older it's the normal storage permission.
- If a folder can't be chosen with the system picker (some phones hide the Downloads root, for example), use **Type a path**, e.g. `/storage/emulated/0/Movies`.
- The APK is signed with a debug key, which is fine for sideloading. Builds from different runs have different keys, so uninstall the old version before installing a newer one.

## Building locally

Requires the [Flutter SDK](https://docs.flutter.dev/get-started/install).

```bash
bash tool/prepare.sh        # generates android/, windows/, linux/ + icons
flutter run                 # or: flutter build apk / windows / linux
flutter test                # runs the picker logic tests
```

On Windows, run `tool/prepare.sh` from Git Bash. The platform folders are generated (and git-ignored) so the repo only holds the app's own code. `tool/patch_platforms.dart` applies the app name, Android permissions and the "open folder" code to them.

## Project layout

```
lib/main.dart             app + theme
lib/home_page.dart        the UI
lib/picker.dart           random-folder logic (pure Dart, tested)
lib/platform_actions.dart folder picker, permissions, open-in-file-manager
test/picker_test.dart     tests for the picking modes
tool/prepare.sh           generates platform folders and icons
tool/patch_platforms.dart customises the generated platform files
assets/icon/              fox logo (SVG source + PNGs)
.github/workflows/        CI build for Android, Windows and Linux
```
