# Project log

Handover notes for whoever picks this project up next. Read this first, then `README.md` (user-facing docs).
Add a dated entry at the top of **Change log** whenever you change something, and keep **Open items** current.

## What this is

Folder Selector: picks a random subfolder of a parent folder. One engine (`src/folder_core.py`) runs behind three
front ends: the Windows desktop app, the Android APK (both Flet, `src/app.py`) and the command line
(`src/folder_selector.py`). Built the same way as `Folder_and_media_processing` (Secure Media Processor): portable
Windows folder committed in `dist/`, APK via `flet build apk`, release `1.0.<run number>` on every push, same updater.

Picking modes, all in `Picker.pick()`:

1. **random**: draw a depth from 1..max; if no folder exists that deep, shrink the range to below it and draw again
   (nothing exists deeper either). Net effect: every depth that exists is equally likely. Then `find_at_depth()`.
2. **fixed**: `find_at_depth(root, n)`: random depth-first walk that backs out of branches that are too shallow.
   Listings are cached per pick, so retries are cheap.
3. **even**: breadth-first scan with reservoir sampling, so every folder down to max depth has the same chance
   without storing the tree. Stops after `EVEN_SCAN_LIMIT` (300,000) folders and reports `partial`.

`NO_LIMIT` (0) means 256 levels in practice. Symlinks and junctions are never followed (no loops). Unreadable
folders count as empty. Hidden = dot-names, plus the Windows Hidden/System attributes.

## Layout

| Path | What |
|---|---|
| `src/folder_core.py` | engine, settings (`settings.json` under `APP_DATA`), recent picks, open-in-Explorer |
| `src/app.py` | Flet GUI (PC and Android) |
| `src/folder_selector.py` | command line |
| `src/updater.py` | self-update from GitHub. Copied from Secure Media Processor; only `REPO`, `APK_ASSET` and names differ |
| `tests/test_core.py` | pytest suite (updater tests adapted from Secure Media Processor) |
| `scripts/` | portable build (`make_portable.py`), icon (`make_icon.py`) |
| `dist/FolderSelector/` | the built portable Windows app, tracked byte-for-byte (`-text -diff`) |
| `.github/workflows/build.yml` | on push to `main`: tests, portable zip, APK, GitHub release |

## Working on it

- Tests: `python -m pytest -q tests` (needs `requirements-dev.txt`; Python 3.11+ for the pyproject test).
- `dist/FolderSelector/app/` is a copy of `src/`. After changing `src/`, rebuild with
  `python scripts/make_portable.py` on Windows, or at least copy the changed `src/` files across with LF endings.
- The UI can be checked without a phone or Windows: `ft.run(app.main, view=ft.AppView.WEB_BROWSER, no_cdn=True)`
  serves it to a browser (`no_cdn` because the web renderer is otherwise fetched from Google's CDN), and
  `FS_MOBILE_PREVIEW=1` gives the phone layout.
- Remotes: the maintainer pushes with `git push personal main`
  (`personal` = https://github.com/kgmeister/Folder-selector).
- Android signing key: kept outside the repository (the maintainer's `signing/` folder, git-ignored). PKCS12,
  alias `upload`, same password for store and key.

## Change log

### 2026-12-15 (later): Open and Copy path did nothing

The result card's **Open** / **Copy path** buttons and the recent-picks entries used
`on_click=lambda e: open_path(p)`. `open_path` is `async`, and Flet only awaits a handler that is itself a coroutine
function, so the lambda created the coroutine and dropped it ("coroutine ... was never awaited"); the clicks did
nothing on the PC and on Android. They now use `opener(path)` / `copier(path)`, which return `async def` handlers.
Checked in a browser: Open receives the path and the clipboard holds it; the old version did neither.
`test_app_click_handlers_are_awaited` fails on any lambda that calls an async function in `app.py`.
**Rule: never wrap an async function in a lambda for a Flet event.**

### 2026-12-15: rebuilt in Python (Flet), like Secure Media Processor

The first version was a Flutter app; replaced so the project is built, released and updated exactly like
`Folder_and_media_processing`.

- Engine `folder_core.py` (three modes above), GUI `app.py` (numbered cards: Parent folder, How deep, Pick; result
  card with Open / Copy path / Again; recent picks), CLI `folder_selector.py` (`--mode`, `--depth`, `--open`,
  `--count`, `--update`).
- Version in the header (local, no network); "Check for updates" shows this and the latest version and asks
  ("Not now" / "Update to 1.0.N"). Android downloads the APK for Android to install.
- Android: "All files access" asked for before choosing a folder (`flet-permission-handler`); Open tries the Files
  app via a `content://com.android.externalstorage.documents/document/<volume>:<path>` address and copies the path
  if no app takes it.
- Fox icon: `src/assets/icon.svg` (source), `icon.png`, `icon.ico`.
- Checked in a browser with Flet 1.1.2 (PC and phone layouts, picking, recent picks, update dialog with a
  simulated newer release). 29 tests pass. Not yet run on Windows or a phone.

## Open items

- Build `dist/FolderSelector` on Windows (`python scripts/make_portable.py`) and commit it.
- Check on a phone: "All files access" flow, folder picker paths, and whether Open reaches the Files app on the
  maintainer's phone (it falls back to copying the path).
