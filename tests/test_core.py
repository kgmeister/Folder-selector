"""Tests for folder_core, the command line and updater.  Run:  python -m pytest -q tests"""
import json, os, sys, threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import folder_core as core   # noqa: E402
import folder_selector       # noqa: E402
import updater               # noqa: E402

@pytest.fixture
def tree(tmp_path):
    """
    root/
      a/  a1/  a1x/
          a2/
      b/
      .hidden/  h1/
      (a file, which is never picked)
    """
    root = tmp_path / "root"
    for rel in ("a/a1/a1x", "a/a2", "b", ".hidden/h1"):
        (root / rel).mkdir(parents=True)
    (root / "a" / "file.txt").write_text("not a folder")
    return root

def collect(root, mode, depth, hidden=False, runs=300) -> set:
    found = set()
    for seed in range(runs):
        r = core.pick(root, core.Options(mode=mode, depth=depth, include_hidden=hidden, seed=seed))
        found.add("/".join(r.parts))
    return found

# ---------------------------------------------------------------- picking
def test_fixed_depth_1_returns_direct_visible_subfolders(tree):
    assert collect(tree, "fixed", 1) == {"a", "b"}

def test_fixed_depth_finds_the_only_deep_folder(tree):
    assert collect(tree, "fixed", 3) == {"a/a1/a1x"}

def test_fixed_depth_deeper_than_the_tree_explains_why(tree):
    with pytest.raises(core.PickError, match="4 levels"):
        core.pick(tree, core.Options(mode="fixed", depth=4))

def test_hidden_folders_only_when_asked(tree):
    assert collect(tree, "fixed", 2, hidden=True) == {"a/a1", "a/a2", ".hidden/h1"}
    assert ".hidden/h1" not in collect(tree, "fixed", 2)

def test_random_depth_with_no_limit_reaches_every_depth(tree):
    depths = {len(p.split("/")) for p in collect(tree, "random", core.NO_LIMIT)}
    assert depths == {1, 2, 3}

def test_random_depth_respects_the_maximum(tree):
    assert collect(tree, "random", 2) == {"a", "b", "a/a1", "a/a2"}

def test_random_depth_gives_each_existing_depth_a_fair_chance(tree):
    counts = {1: 0, 2: 0, 3: 0}
    for seed in range(3000):
        counts[core.pick(tree, core.Options(mode="random", depth=10, seed=seed)).depth] += 1
    assert all(800 < c < 1200 for c in counts.values()), counts

def test_even_odds_can_return_every_folder_equally(tree):
    counts = {}
    for seed in range(5000):
        r = core.pick(tree, core.Options(mode="even", depth=core.NO_LIMIT, seed=seed))
        counts["/".join(r.parts)] = counts.get("/".join(r.parts), 0) + 1
    assert set(counts) == {"a", "b", "a/a1", "a/a2", "a/a1/a1x"}
    assert all(800 < c < 1200 for c in counts.values()), counts
    r = core.pick(tree, core.Options(mode="even", depth=1, seed=1))
    assert r.candidates == 2 and r.depth == 1

def test_result_path_and_details(tree):
    r = core.pick(tree, core.Options(mode="fixed", depth=3))
    assert r.path == tree / "a" / "a1" / "a1x" and r.name == "a1x" and r.depth == 3 and r.scanned >= 3

def test_empty_and_missing_folders_give_plain_errors(tree):
    with pytest.raises(core.PickError, match="no subfolders"):
        core.pick(tree / "b", core.Options(mode="random", depth=0))
    with pytest.raises(core.PickError, match="no subfolders"):
        core.pick(tree / "b", core.Options(mode="even", depth=0))
    with pytest.raises(core.PickError, match="does not exist"):
        core.pick(tree / "nope", core.Options())

@pytest.mark.skipif(not hasattr(os, "symlink"), reason="no symlinks")
def test_symlinks_are_never_followed(tree):
    try:
        os.symlink(tree, tree / "b" / "loop", target_is_directory=True)
    except OSError:
        pytest.skip("creating symlinks is not allowed here")
    assert "b/loop" not in collect(tree, "fixed", 2)
    with pytest.raises(core.PickError):                 # b's only entry is the link: nothing to pick
        core.pick(tree / "b", core.Options(mode="even", depth=0))

def test_system_folders_are_skipped(tree):
    (tree / "b" / "$RECYCLE.BIN").mkdir()
    (tree / "b" / "System Volume Information").mkdir()
    with pytest.raises(core.PickError):
        core.pick(tree / "b", core.Options(mode="fixed", depth=1))

def test_cancel_stops_a_pick(tree):
    cancel = threading.Event(); cancel.set()
    with pytest.raises(core.Cancelled):
        core.Picker(core.Options(mode="even", depth=0), cancel).pick(tree)

def test_unlimited_depth_handles_a_deep_chain(tmp_path):
    deep = tmp_path.joinpath(*[f"d{i}" for i in range(60)])
    deep.mkdir(parents=True)
    r = core.pick(tmp_path, core.Options(mode="fixed", depth=60))
    assert r.depth == 60 and r.path == deep
    assert core.pick(tmp_path, core.Options(mode="random", depth=0, seed=3)).depth in range(1, 61)

# ---------------------------------------------------------------- settings
def test_settings_round_trip_and_history(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SETTINGS_FILE", tmp_path / "data" / "settings.json")
    s = core.load_settings()
    assert s["mode"] == "random" and s["history"] == []
    s.update(root=str(tmp_path), mode="even", max_depth=0)
    for i in range(30):
        core.add_to_history(s, tmp_path / f"f{i}")
    core.add_to_history(s, tmp_path / "f5")                 # a repeat moves to the top, no duplicates
    core.save_settings(s)
    s2 = core.load_settings()
    assert s2["mode"] == "even" and s2["max_depth"] == 0 and s2["root"] == str(tmp_path)
    assert len(s2["history"]) == core.HISTORY_LENGTH and s2["history"][0].endswith("f5")
    assert len(set(s2["history"])) == len(s2["history"])

def test_broken_settings_file_falls_back_to_defaults(tmp_path, monkeypatch):
    f = tmp_path / "settings.json"; f.write_text("{not json")
    monkeypatch.setattr(core, "SETTINGS_FILE", f)
    assert core.load_settings()["mode"] == "random"
    f.write_text(json.dumps({"mode": "sideways", "history": "x", "evil": 1}))
    s = core.load_settings()
    assert s["mode"] == "random" and s["history"] == [] and "evil" not in s

# ---------------------------------------------------------------- command line
def test_command_line_prints_a_pick(tree, capsys):
    assert folder_selector.main([str(tree), "--mode", "fixed", "--depth", "3"]) == 0
    assert capsys.readouterr().out.strip() == str((tree / "a" / "a1" / "a1x").resolve())
    assert folder_selector.main([str(tree / "b")]) == 2
    assert "no subfolders" in capsys.readouterr().err

# ---------------------------------------------------------------- Android
def test_android_folder_address_for_the_files_app():
    pytest.importorskip("flet")
    import app
    assert app.android_folder_uri("/storage/emulated/0/DCIM/Camera") == \
        "content://com.android.externalstorage.documents/document/primary%3ADCIM%2FCamera"
    assert app.android_folder_uri("/storage/1A2B-3C4D/Movies") == \
        "content://com.android.externalstorage.documents/document/1A2B-3C4D%3AMovies"
    assert app.android_folder_uri("/data/user/0/x") is None

@pytest.mark.skipif(sys.version_info < (3, 11), reason="tomllib needs Python 3.11")
def test_android_package_id_never_changes():
    """Android only installs an update over an app with the same id (and signing key)."""
    import tomllib
    p = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert p["project"]["name"] == "folder-selector" and p["tool"]["flet"]["org"] == "io.github.kgmeister"
    assert p["tool"]["flet"]["app"] == {"path": "src", "module": "app"}

# ---------------------------------------------------------------- updater
def fake_github(monkeypatch, files: dict, tamper: str = ""):
    """Serve `files` ({path under src/: bytes}) the way GitHub's tree API and raw file host would."""
    blobs = {p: updater._blob_sha(d) for p, d in files.items()}
    def get(url, accept=""):
        if url.endswith("/git/trees/COMMIT"):
            return json.dumps({"tree": [{"path": "src", "type": "tree", "sha": "SRCTREE"},
                                        {"path": "dist", "type": "tree", "sha": "DIST"}]}).encode()
        if "/git/trees/SRCTREE" in url:
            return json.dumps({"tree": [{"path": p, "type": "blob", "sha": b} for p, b in blobs.items()]}).encode()
        assert url.startswith("https://raw.githubusercontent.com/") and "/COMMIT/src/" in url, url
        rel = url.split("/COMMIT/src/", 1)[1]
        return files[rel] + (b"tampered" if rel == tamper else b"")
    monkeypatch.setattr(updater, "_get", get)

def point_updater_at(app: Path, monkeypatch):
    for name, value in (("APP_DIR", app), ("CONFIG_FILE", app / "update_config.json"),
                        ("VERSION_FILE", app / ".installed_version"), ("MANIFEST_FILE", app / ".installed_files"),
                        ("BACKUP_DIR", app / ".update_backup"), ("RELEASE_FILE", app / ".release_version")):
        monkeypatch.setattr(updater, name, value)

def test_updater_snapshot_install(tmp_path, monkeypatch):
    app = tmp_path / "app"; app.mkdir()
    (app / "folder_core.py").write_text("OLD = 1\n"); (app / "gone.py").write_text("x = 1\n")
    (app / "update_config.json").write_text(json.dumps({"github_token": ""}))
    (app / ".installed_files").write_text("folder_core.py\ngone.py\n")
    point_updater_at(app, monkeypatch)
    fake_github(monkeypatch, {"folder_core.py": b"NEW = 2\n", "app.py": b"print('hi')\n", "assets/icon.png": b"PNG",
                              "update_config.json": b'{"github_token": "FROM-REPO"}'})
    msg = updater.apply(updater.UpdateInfo(None, "COMMIT", "2026-11-12", "test"))
    assert (app / "folder_core.py").read_text() == "NEW = 2\n" and (app / "app.py").exists()
    assert (app / "assets" / "icon.png").read_bytes() == b"PNG"               # subfolders of src/ too
    assert not (app / "dist").exists()                                      # nothing outside src/ is fetched
    assert not (app / "gone.py").exists()                                   # deleted upstream -> backed up
    assert "FROM-REPO" not in (app / "update_config.json").read_text()      # local config never replaced
    assert list((app / ".update_backup").rglob("gone.py")) and "Installed" in msg
    assert (app / ".installed_version").read_text().strip() == "COMMIT"

def test_updater_refuses_broken_snapshot(tmp_path, monkeypatch):
    app = tmp_path / "app"; app.mkdir(); (app / "folder_core.py").write_text("OLD = 1\n")
    point_updater_at(app, monkeypatch)
    fake_github(monkeypatch, {"folder_core.py": b"def broken(:\n"})
    with pytest.raises(updater.UpdateError):
        updater.apply(updater.UpdateInfo(None, "COMMIT", "", ""))
    assert (app / "folder_core.py").read_text() == "OLD = 1\n"

def test_updater_refuses_tampered_download(tmp_path, monkeypatch):
    app = tmp_path / "app"; app.mkdir(); (app / "folder_core.py").write_text("OLD = 1\n")
    point_updater_at(app, monkeypatch)
    fake_github(monkeypatch, {"folder_core.py": b"NEW = 2\n", "app.py": b"x = 1\n"}, tamper="app.py")
    with pytest.raises(updater.UpdateError, match="hash"):
        updater.apply(updater.UpdateInfo(None, "COMMIT", "", ""))
    assert (app / "folder_core.py").read_text() == "OLD = 1\n" and not (app / "app.py").exists()

def test_blob_sha_matches_git():
    assert updater._blob_sha(b"hello\n") == "ce013625030ba8dba906f756967f9e9ca394464a"    # git hash-object

def fake_releases(monkeypatch, releases: list, compare_status: str = "behind"):
    """GitHub's release list (newest first), commit lookup and compare API."""
    def get(url, accept=""):
        if "/releases?" in url:
            return json.dumps(releases).encode()
        if "/compare/" in url:
            return json.dumps({"status": compare_status}).encode()
        if "/commits/" in url:
            return json.dumps({"commit": {"message": "Fix things\n\nmore"}}).encode()
        raise AssertionError(url)
    monkeypatch.setattr(updater, "_get", get)

def release(n: int, sha: str, apk: bool = True) -> dict:
    assets = [{"name": "FolderSelector-portable.zip", "browser_download_url": f"https://x/{n}.zip"}]
    if apk:
        assets.append({"name": "FolderSelector.apk", "browser_download_url": f"https://x/{n}.apk"})
    return {"tag_name": f"1.0.{n}", "target_commitish": sha, "published_at": f"2026-11-{n:02d}T10:00:00Z",
            "draft": False, "prerelease": False, "assets": assets}

def installed_copy(tmp_path, monkeypatch, sha=None, name=None) -> Path:
    app = tmp_path / "app"; app.mkdir()
    if sha: (app / ".installed_version").write_text(sha + "\n")
    if name: (app / ".release_version").write_text(name + "\n")
    point_updater_at(app, monkeypatch)
    monkeypatch.setattr(updater, "RELEASE_FILE", app / ".release_version")
    monkeypatch.setattr(updater, "is_git_checkout", lambda: False)
    return app

def test_version_shown_without_network(tmp_path, monkeypatch):
    installed_copy(tmp_path, monkeypatch, sha="a" * 40, name="1.0.6")
    monkeypatch.setattr(updater, "_get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("went online")))
    assert updater.describe_local() == "1.0.6"
    (updater.RELEASE_FILE).unlink()
    assert updater.describe_local() == "commit aaaaaaa"

def test_apk_version_comes_from_build_info(tmp_path, monkeypatch):
    """Flet's packager drops '.files' from the APK, so the Android build writes build_info.json."""
    app = installed_copy(tmp_path, monkeypatch)
    monkeypatch.setattr(updater, "BUILD_INFO_FILE", app / "build_info.json")
    assert updater.describe_local() == "unknown"
    (app / "build_info.json").write_text(json.dumps({"version": "1.0.4", "commit": "d" * 40}))
    assert updater.describe_local() == "1.0.4" and updater.local_version() == "d" * 40
    fake_releases(monkeypatch, [release(4, "d" * 40)])
    info = updater.check()
    assert info.up_to_date and info.local_name == "1.0.4"

def test_update_check_reports_this_and_latest_version(tmp_path, monkeypatch):
    installed_copy(tmp_path, monkeypatch, sha="a" * 40, name="1.0.6")
    fake_releases(monkeypatch, [release(7, "b" * 40), release(6, "a" * 40)])
    info = updater.check()
    assert (info.local_name, info.remote_name, info.remote) == ("1.0.6", "1.0.7", "b" * 40)
    assert not info.up_to_date and info.remote_message == "Fix things" and info.download_url == ""

def test_update_check_up_to_date_and_newer_than_release(tmp_path, monkeypatch):
    installed_copy(tmp_path, monkeypatch, sha="b" * 40)
    fake_releases(monkeypatch, [release(7, "b" * 40), release(6, "a" * 40)])
    info = updater.check()
    assert info.up_to_date and not info.local_ahead and info.local_name == "1.0.7"   # name found from the list
    monkeypatch.setattr(updater, "local_version", lambda: "c" * 40)          # a commit with no release yet
    fake_releases(monkeypatch, [release(7, "b" * 40)], compare_status="ahead")
    info = updater.check()
    assert info.up_to_date and info.local_ahead
    fake_releases(monkeypatch, [release(7, "b" * 40)], compare_status="behind")
    assert not updater.check().up_to_date

def test_snapshot_update_records_the_release_version(tmp_path, monkeypatch):
    app = installed_copy(tmp_path, monkeypatch, sha="a" * 40, name="1.0.6")
    fake_github(monkeypatch, {"app.py": b"x = 1\n"})
    msg = updater.apply(updater.UpdateInfo("a" * 40, "COMMIT", "", "", remote_name="1.0.7"))
    assert "1.0.7" in msg and updater.describe_local() == "1.0.7"
    assert (app / ".installed_version").read_text().strip() == "COMMIT"

def test_android_update_check_uses_latest_release_apk(tmp_path, monkeypatch):
    installed_copy(tmp_path, monkeypatch, sha="a" * 40, name="1.0.6")
    monkeypatch.setattr(updater, "ANDROID", True)
    fake_releases(monkeypatch, [release(8, "c" * 40, apk=False), release(7, "b" * 40), release(6, "a" * 40)])
    info = updater.check()                    # 1.0.8's Android build failed: the phone is offered 1.0.7
    assert (info.local_name, info.remote_name) == ("1.0.6", "1.0.7") and not info.up_to_date
    assert info.download_url == "https://x/7.apk"
    with pytest.raises(updater.UpdateError):          # code is never swapped inside the APK
        updater.apply(info)
    fake_releases(monkeypatch, [release(8, "c" * 40, apk=False)])
    with pytest.raises(updater.UpdateError, match="No release has an Android app"):
        updater.check()

def test_version_shown_without_network(tmp_path, monkeypatch):
    installed_copy(tmp_path, monkeypatch, sha="a" * 40, name="1.0.6")
    monkeypatch.setattr(updater, "_get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("went online")))
    assert updater.describe_local() == "1.0.6"
    (updater.RELEASE_FILE).unlink()
    assert updater.describe_local() == "commit aaaaaaa"

def test_apk_version_comes_from_build_info(tmp_path, monkeypatch):
    """Flet's packager drops '.files' from the APK, so the Android build writes build_info.json."""
    app = installed_copy(tmp_path, monkeypatch)
    monkeypatch.setattr(updater, "BUILD_INFO_FILE", app / "build_info.json")
    assert updater.describe_local() == "unknown"
    (app / "build_info.json").write_text(json.dumps({"version": "1.0.4", "commit": "d" * 40}))
    assert updater.describe_local() == "1.0.4" and updater.local_version() == "d" * 40
    fake_releases(monkeypatch, [release(4, "d" * 40)])
    info = updater.check()
    assert info.up_to_date and info.local_name == "1.0.4"

def test_update_check_reports_this_and_latest_version(tmp_path, monkeypatch):
    installed_copy(tmp_path, monkeypatch, sha="a" * 40, name="1.0.6")
    fake_releases(monkeypatch, [release(7, "b" * 40), release(6, "a" * 40)])
    info = updater.check()
    assert (info.local_name, info.remote_name, info.remote) == ("1.0.6", "1.0.7", "b" * 40)
    assert not info.up_to_date and info.remote_message == "Fix things" and info.download_url == ""

def test_update_check_up_to_date_and_newer_than_release(tmp_path, monkeypatch):
    installed_copy(tmp_path, monkeypatch, sha="b" * 40)
    fake_releases(monkeypatch, [release(7, "b" * 40), release(6, "a" * 40)])
    info = updater.check()
    assert info.up_to_date and not info.local_ahead and info.local_name == "1.0.7"   # name found from the list
    monkeypatch.setattr(updater, "local_version", lambda: "c" * 40)          # a commit with no release yet
    fake_releases(monkeypatch, [release(7, "b" * 40)], compare_status="ahead")
    info = updater.check()
    assert info.up_to_date and info.local_ahead
    fake_releases(monkeypatch, [release(7, "b" * 40)], compare_status="behind")
    assert not updater.check().up_to_date

def test_snapshot_update_records_the_release_version(tmp_path, monkeypatch):
    app = installed_copy(tmp_path, monkeypatch, sha="a" * 40, name="1.0.6")
    fake_github(monkeypatch, {"app.py": b"x = 1\n"})
    msg = updater.apply(updater.UpdateInfo("a" * 40, "COMMIT", "", "", remote_name="1.0.7"))
    assert "1.0.7" in msg and updater.describe_local() == "1.0.7"
    assert (app / ".installed_version").read_text().strip() == "COMMIT"

def test_android_update_check_uses_latest_release_apk(tmp_path, monkeypatch):
    installed_copy(tmp_path, monkeypatch, sha="a" * 40, name="1.0.6")
    monkeypatch.setattr(updater, "ANDROID", True)
    fake_releases(monkeypatch, [release(8, "c" * 40, apk=False), release(7, "b" * 40), release(6, "a" * 40)])
    info = updater.check()                    # 1.0.8's Android build failed: the phone is offered 1.0.7
    assert (info.local_name, info.remote_name) == ("1.0.6", "1.0.7") and not info.up_to_date
    assert info.download_url == "https://x/7.apk"
    with pytest.raises(updater.UpdateError):          # code is never swapped inside the APK
        updater.apply(info)
    fake_releases(monkeypatch, [release(8, "c" * 40, apk=False)])
    with pytest.raises(updater.UpdateError, match="No release has an Android app"):
        updater.check()

def test_app_click_handlers_are_awaited():
    """Flet only awaits a handler that is itself `async def`. `on_click=lambda e: some_async(x)` creates the
    coroutine and drops it, so the button silently does nothing (this broke Open and Copy path once)."""
    import ast
    tree = ast.parse((ROOT / "src" / "app.py").read_text(encoding="utf-8"))
    async_names = {n.name for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef)}
    bad = [f"line {n.lineno}: lambda calls async {n.body.func.id}()" for n in ast.walk(tree)
           if isinstance(n, ast.Lambda) and isinstance(n.body, ast.Call)
           and isinstance(n.body.func, ast.Name) and n.body.func.id in async_names]
    assert not bad, bad
