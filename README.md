# Folder Selector

<img src="src/assets/icon.png" width="96" align="right" alt="Fox peeking out of a folder">

Can't decide what to watch, read, play or edit next? Point the fox at a folder and it digs up a random subfolder:
directly inside, at a depth you choose, or anywhere in the tree. The PC app, the Android app and the command line
run the same engine.

## Get it (Windows, portable)

One folder, nothing installed, nothing written outside it.

1. `git clone` this repository (the ready-to-run app is in `dist\FolderSelector`), or download
   `FolderSelector-portable.zip` from the latest [release](https://github.com/kgmeister/Folder-selector/releases).
2. If you downloaded the zip: right-click it > **Properties** > tick **Unblock** > **OK**, then unzip it anywhere.
   Without this, Windows marks the extracted files as coming from the internet and Smart App Control blocks them.
   (Already unzipped: `Get-ChildItem -Recurse <folder> | Unblock-File` in PowerShell.)
3. Double-click **Folder Selector.cmd**. A console window flashes briefly, then the app opens.

```
FolderSelector\
  Folder Selector.cmd   starts the app
  app\                  the app (a copy of src\)
  runtime\              its own Python (official python.org files) and libraries
  data\                 settings and recent picks: everything the app writes
```

To remove it, delete the folder. The program that runs is Python's own `pythonw.exe`, signed by the Python Software
Foundation, so it works with Windows 11 Smart App Control turned on.

## Get it (Android)

1. On the phone, open the latest [release](https://github.com/kgmeister/Folder-selector/releases) and download
   `FolderSelector.apk`.
2. Open it and tap **Install** (the first time, Android asks you to allow installs from your browser).
3. In the app, **Choose folder** asks for Android's **All files access**: turn it on, then come back. It is needed to
   see the folders inside shared storage such as `Movies`, `DCIM` and `Download`. The app only lists folder names;
   it never changes, moves or uploads anything.

**Updates**: **Check for updates** shows this version and the latest one and, if there is a newer one, downloads
its APK; Android installs it over the old one and keeps your settings.

## Using the app

**1. Parent folder**: choose it, or type/paste a path and press Enter. **2. How deep**:

| Mode | What it picks |
|---|---|
| Random (default) | A random depth from 1 to **Max depth** (or *No limit*), every depth that exists equally likely, then a random folder at that depth |
| Fixed | A folder exactly **Depth** levels below the parent (1 = directly inside) |
| Even odds | Every folder down to **Max depth** has exactly the same chance. Scans the tree first, so it is slower on huge folders (it stops after 300,000 folders and picks from those) |

**3. Pick**: the fox digs up a folder. **Open** shows it in Explorer (on a phone: the Files app), **Copy path**
copies it, **Again** picks another. Recent picks are listed below; tap one to open it.

Hidden folders (names starting with `.`, and on Windows folders marked Hidden or System) are left out unless you
tick **Include hidden folders**. Recycle bins and `System Volume Information` are always left out. Shortcuts to other
folders (symlinks, junctions) are never followed, so the fox can't go round in circles. Folders the app isn't allowed
to read count as empty.

Settings and recent picks are remembered: `data\` in the portable folder, `%LOCALAPPDATA%\FolderSelector` when run
from source.

## Command line

```
python src/folder_selector.py "D:\Movies"                          random depth, up to 3 levels
python src/folder_selector.py "D:\Movies" --mode fixed --depth 2   exactly 2 levels deep
python src/folder_selector.py "D:\Movies" --mode even --depth 0    any folder, all equally likely
python src/folder_selector.py "D:\Movies" --open --count 3         pick 3, open each
```

It prints the picked folder's full path.

## Updates (PC)

Every build is a numbered release (`1.0.<build>`). The app shows its own version in the top right (from the copy
itself, no network); **Check for updates** shows it next to the latest release, and asks before updating.
From the command line: `python src/folder_selector.py --update`. The app only goes online when you press
**Check for updates**.

- **In a git clone** (including the app in `dist\`): `git pull --ff-only`. It refuses to run over uncommitted changes.
- **Portable app from the zip**: downloads only the app files (`src/`), checks each against GitHub's hash and that it
  compiles, backs up replaced files to `.update_backup\`, updates the libraries if `requirements.txt` changed, and
  offers **Restart now**.

The repository is public, so no credentials are needed. If it is ever made private, put a read-only token in
`update_config.json` in the app's folder: `{"github_token": "github_pat_..."}`. That file is git-ignored; never
commit it.

## Development

```
pip install -r requirements-dev.txt
python src/app.py [folder]              # desktop app
python src/folder_selector.py [folder]  # command line
python -m pytest -q tests
python scripts/make_portable.py         # rebuilds dist\FolderSelector; commit it with the code
set FS_MOBILE_PREVIEW=1 && python src/app.py   # the phone layout in a phone-sized window
```

```
src/                    the app (copied as-is to the portable app's app\ folder)
  app.py                desktop and Android app (Flet)
  folder_selector.py    command line
  folder_core.py        the picking engine used by both, plus settings
  updater.py            "Check for updates"
  assets/               the fox icon (icon.svg is the source)
  requirements.txt
scripts/
  make_portable.py      builds dist\FolderSelector
  make_icon.py          renders icon.svg into icon.png and icon.ico
tests/                  pytest suite
dist/                   the built portable app
pyproject.toml          Android build settings (flet build apk)
requirements-dev.txt    src/requirements.txt + pytest
```

### Builds

Every push to `main` runs `.github/workflows/build.yml`: tests, the portable Windows zip and the APK, published
together as release `1.0.<run number>`. The APK is signed with one fixed key, because Android only installs an update
signed with the same key as the installed app. The key is not in this repository; the build reads it from two
GitHub Actions secrets, `ANDROID_KEYSTORE_BASE64` and `ANDROID_KEYSTORE_PASSWORD` (key alias `upload`). Without them
the Android build stops with an error and the release contains only the Windows zip.
