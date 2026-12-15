#!/usr/bin/env python3
"""
Folder Selector - the app (Flet), for the PC and as the Android APK. Same engine as the command line
(folder_core.py), so both pick the same way.

    pip install -r src/requirements.txt
    python src/app.py [parent folder]

Layout: 1. Parent folder  ->  2. How deep  ->  3. Pick (result, open, copy), then the recent picks.
The only network access is "Check for updates", and only when it is clicked.
On a phone: one column, and "All files access" is asked for before a folder can be chosen.
FS_MOBILE_PREVIEW=1 shows the phone layout in a phone-sized window on the PC.
"""
import asyncio, os, sys, threading, time
from pathlib import Path
from typing import Optional
from urllib.parse import quote

import flet as ft

import folder_core as core
import updater

APP_TITLE = "Folder Selector"
ASSETS = Path(__file__).resolve().parent / "assets"
SLIDER_MAX = 16                  # last slider position = "No limit" (random / even odds)
FIXED_MAX = 15
MIN_SPIN = 0.35                  # seconds: a pick that is instant still feels like a roll of the dice

def section(number: int, title: str, body: ft.Control) -> ft.Card:
    head = ft.Row([ft.Container(ft.Text(str(number), weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                                bgcolor=ft.Colors.DEEP_ORANGE_600, border_radius=14, width=28, height=28,
                                alignment=ft.Alignment.CENTER),
                   ft.Text(title, size=18, weight=ft.FontWeight.W_600)], spacing=10)
    return ft.Card(ft.Container(ft.Column([head, body], spacing=12), padding=16))

MODE_HELP = {
    "random": "A random depth from 1 to the maximum is chosen first (every depth that exists is equally likely), "
              "then a random folder at that depth.",
    "fixed": "Always lands exactly this many levels below the parent folder. 1 means a folder directly inside it.",
    "even": "Every folder down to the maximum depth has exactly the same chance. Looks at the whole tree first, "
            "so it can take a moment on very large folders.",
}

def android_folder_uri(path: str) -> Optional[str]:
    """/storage/emulated/0/DCIM/Camera -> the Files app's address for that folder."""
    p = path.rstrip("/")
    for base, volume in (("/storage/emulated/0", "primary"), ("/sdcard", "primary")):
        if p == base or p.startswith(base + "/"):
            rel = p[len(base):].lstrip("/")
            break
    else:
        if not p.startswith("/storage/"):
            return None
        volume, _, rel = p[len("/storage/"):].partition("/")
    doc = quote(f"{volume}:{rel}", safe="")
    return f"content://com.android.externalstorage.documents/document/{doc}"

def main(page: ft.Page):
    page.title = APP_TITLE
    page.theme = ft.Theme(color_scheme_seed=ft.Colors.DEEP_ORANGE)
    page.theme_mode = ft.ThemeMode.SYSTEM
    on_android = page.platform == ft.PagePlatform.ANDROID
    preview = os.environ.get("FS_MOBILE_PREVIEW") == "1"
    mobile = on_android or page.platform == ft.PagePlatform.IOS or preview
    dlg_w = None if mobile else 460          # dialogs: fixed width on the PC, screen width on a phone
    page.padding = 8 if mobile else 16
    if not mobile or preview:
        page.window.width, page.window.height = (412, 860) if preview else (640, 900)
        page.window.min_width, page.window.min_height = (360, 600) if preview else (480, 640)
        page.window.icon = str(ASSETS / "icon.ico")

    picker = ft.FilePicker()
    clipboard = ft.Clipboard()
    settings = core.load_settings()
    state = {"busy": False, "cancel": None, "result": None}

    def save():
        core.save_settings(settings)

    def toast(text: str):
        page.show_dialog(ft.SnackBar(ft.Text(text)))

    def show_error(title: str, text: str):
        page.show_dialog(ft.AlertDialog(
            modal=True, title=ft.Text(title), content=ft.Text(text, selectable=True, width=dlg_w),
            actions=[ft.TextButton("OK", on_click=lambda ev: page.pop_dialog())]))

    # ---------------- 1. Parent folder ----------------
    folder_field = ft.TextField(label="Parent folder", expand=True, dense=True,
                                hint_text="Choose a folder, or type or paste its path and press Enter")
    folder_info = ft.Text("No folder selected.", size=13, color=ft.Colors.ON_SURFACE_VARIANT)

    async def pick_directory(title: str, start: Optional[str]) -> Optional[str]:
        """Windows' folder dialog fails when told to start in a folder that does not exist: start in the nearest
        existing parent, retry without a start folder, and report anything else instead of crashing."""
        start_p = Path(start) if start else None
        while start_p is not None and not start_p.is_dir():
            start_p = start_p.parent if start_p.parent != start_p else None
        error = None
        for initial in ([str(start_p), None] if start_p else [None]):
            try:
                return await picker.get_directory_path(dialog_title=title, initial_directory=initial)
            except Exception as exc:          # noqa: BLE001 - shown to the user below
                error = exc
        show_error("Could not open the folder dialog", f"{error}")
        return None

    perms = None
    if on_android:
        import flet_permission_handler as fph      # Android only; not needed (or installed) on the PC
        perms = fph.PermissionHandler()

    async def storage_allowed() -> bool:
        """Android: looking inside shared folders (DCIM, Movies, Download, ...) needs 'All files access'."""
        if perms is None:
            return True
        try:
            if await perms.get_status(fph.Permission.MANAGE_EXTERNAL_STORAGE) == fph.PermissionStatus.GRANTED:
                return True
        except Exception as exc:        # noqa: BLE001
            show_error("Could not check storage access", f"{exc}")
            return False
        result = {}
        done = asyncio.Event()

        async def allow(ev):
            page.pop_dialog()
            try:      # opens Android's "All files access" switch for this app
                result["status"] = await perms.request(fph.Permission.MANAGE_EXTERNAL_STORAGE)
            except Exception as exc:    # noqa: BLE001
                show_error("Could not ask for storage access", f"{exc}")
            done.set()

        def not_now(ev):
            page.pop_dialog()
            done.set()

        page.show_dialog(ft.AlertDialog(
            modal=True, title=ft.Text("Allow access to your folders"),
            content=ft.Text("To look inside your folders, the app needs Android's 'All files access'. Android will "
                            "show a switch: turn it on, then come back.\n\nThe app only lists folder names. It never "
                            "changes, moves or uploads anything.", width=dlg_w),
            actions=[ft.TextButton("Not now", on_click=not_now),
                     ft.FilledButton("Allow", icon=ft.Icons.LOCK_OPEN, on_click=allow)]))
        await done.wait()
        return result.get("status") == fph.PermissionStatus.GRANTED

    async def describe_root(root: Path):
        n = await asyncio.to_thread(lambda: len(core.Picker(build_options()).list_dir(root)))
        folder_info.value = (f"{n:,} folder{'s' if n != 1 else ''} directly inside." if n else
                             "This folder has no subfolders (with the current settings).")
        folder_info.color = ft.Colors.ON_SURFACE_VARIANT if n else ft.Colors.ORANGE_800
        page.update()

    async def set_root(path: str):
        root = Path(path).expanduser()
        if not root.is_dir():
            folder_info.value, folder_info.color = f"Not a folder (or not readable): {path}", ft.Colors.ERROR
            page.update()
            return
        root = root.resolve()
        settings["root"] = str(root)
        save()
        folder_field.value = str(root)
        state["result"] = None
        show_result()
        refresh()
        await describe_root(root)

    async def choose_folder(e):
        if not await storage_allowed():
            folder_info.value = "No access to your folders yet: tap 'Choose folder' again to allow it."
            page.update()
            return
        path = await pick_directory("Choose the parent folder", settings["root"])
        if path:
            await set_root(path)

    async def typed_folder(e):
        text = (folder_field.value or "").strip().strip('"')
        if text and text != settings["root"]:
            if await storage_allowed():
                await set_root(text)

    folder_field.on_submit = typed_folder
    choose_btn = ft.FilledButton("Choose folder...", icon=ft.Icons.FOLDER_OPEN, on_click=choose_folder)

    # ---------------- 2. How deep ----------------
    mode_btn = ft.SegmentedButton(
        # Phone: text only, so all three fit across a portrait screen.
        segments=[ft.Segment(value="random", icon=None if mobile else ft.Icon(ft.Icons.CASINO_OUTLINED), label="Random"),
                  ft.Segment(value="fixed", icon=None if mobile else ft.Icon(ft.Icons.STRAIGHTEN), label="Fixed"),
                  ft.Segment(value="even", icon=None if mobile else ft.Icon(ft.Icons.BALANCE), label="Even odds")],
        selected=[settings["mode"]], show_selected_icon=False)
    mode_help = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
    depth_label = ft.Text("", size=14)
    depth_value = ft.Text("", size=16, weight=ft.FontWeight.W_600, color=ft.Colors.PRIMARY)
    slider = ft.Slider(min=1, max=SLIDER_MAX, divisions=SLIDER_MAX - 1, round=0)
    cb_hidden = ft.Checkbox(label="Include hidden folders", value=bool(settings["include_hidden"]))

    def mode() -> str:
        return (mode_btn.selected or ["random"])[0]

    def slider_to_depth(v) -> int:
        v = int(round(v or 1))
        return core.NO_LIMIT if mode() != "fixed" and v >= SLIDER_MAX else v

    def sync_depth_controls():
        m = mode()
        mode_help.value = MODE_HELP[m]
        if m == "fixed":
            slider.max, slider.divisions = FIXED_MAX, FIXED_MAX - 1
            slider.value = max(1, min(FIXED_MAX, int(settings["fixed_depth"])))
            depth_label.value = "Depth"
        else:
            slider.max, slider.divisions = SLIDER_MAX, SLIDER_MAX - 1
            d = int(settings["max_depth"])
            slider.value = SLIDER_MAX if d == core.NO_LIMIT else max(1, min(SLIDER_MAX - 1, d))
            depth_label.value = "Max depth"
        d = slider_to_depth(slider.value)
        depth_value.value = "No limit" if d == core.NO_LIMIT else str(d)

    def on_mode(e):
        settings["mode"] = mode()
        save()
        sync_depth_controls()
        page.update()

    def on_slider(e):
        d = slider_to_depth(slider.value)
        settings["fixed_depth" if mode() == "fixed" else "max_depth"] = d
        depth_value.value = "No limit" if d == core.NO_LIMIT else str(d)
        page.update()

    async def on_hidden(e):
        settings["include_hidden"] = bool(cb_hidden.value)
        save()
        if settings["root"] and Path(settings["root"]).is_dir():
            await describe_root(Path(settings["root"]))

    mode_btn.on_change = on_mode
    slider.on_change = on_slider
    slider.on_change_end = lambda e: save()
    cb_hidden.on_change = on_hidden

    def build_options() -> core.Options:
        m = mode()
        depth = int(settings["fixed_depth"]) if m == "fixed" else int(settings["max_depth"])
        return core.Options(mode=m, depth=depth, include_hidden=bool(settings["include_hidden"]))

    # ---------------- 3. Pick ----------------
    pick_btn = ft.FilledButton("Pick a random folder", icon=ft.Icons.CASINO, height=56, expand=True,
                               style=ft.ButtonStyle(text_style=ft.TextStyle(size=17, weight=ft.FontWeight.W_600),
                                                    shape=ft.RoundedRectangleBorder(radius=16)))
    stop_btn = ft.OutlinedButton("Stop", icon=ft.Icons.STOP, height=56, visible=False)
    busy_bar = ft.ProgressBar(bar_height=4, border_radius=2, visible=False)
    busy_text = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT, visible=False)
    result_box = ft.Container()

    async def open_path(path: str):
        if not Path(path).is_dir():
            toast("That folder no longer exists.")
            return
        if on_android:
            uri = android_folder_uri(path)
            try:
                if uri and await ft.UrlLauncher().launch_url(uri, mode=ft.LaunchMode.EXTERNAL_APPLICATION) is not False:
                    return
            except Exception:           # noqa: BLE001 - no app took it: fall back to copying the path
                pass
            await clipboard.set(path)
            toast("Couldn't open the Files app, so the path was copied instead.")
            return
        if not core.open_folder(path):
            await clipboard.set(path)
            toast("Couldn't open the folder, so the path was copied instead.")

    async def copy_path(path: str):
        await clipboard.set(path)
        toast("Path copied")

    # Click handlers must themselves be async functions: Flet only awaits a handler that is a coroutine function,
    # so `lambda e: open_path(p)` would create the coroutine and drop it, and the button would do nothing.
    def opener(path: str):
        async def handler(e):
            await open_path(path)
        return handler

    def copier(path: str):
        async def handler(e):
            await copy_path(path)
        return handler

    def show_result():
        r: Optional[core.PickResult] = state["result"]
        err = state.get("error")
        if r is None and not err:
            result_box.content = ft.Container(
                ft.Row([ft.Image(src="icon.png", width=52, height=52, opacity=0.85),
                        ft.Text("Choose a parent folder, then press the button. The fox digs up a folder for you."
                                if not settings["root"] else "Ready. Press the button to dig up a random folder.",
                                size=13, expand=True)], spacing=14),
                padding=16, border_radius=12, border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT))
            return
        if r is None:
            result_box.content = ft.Container(
                ft.Row([ft.Icon(ft.Icons.SEARCH_OFF, color=ft.Colors.ON_ERROR_CONTAINER),
                        ft.Text(err, color=ft.Colors.ON_ERROR_CONTAINER, expand=True, selectable=True)], spacing=12),
                padding=16, border_radius=12, bgcolor=ft.Colors.ERROR_CONTAINER)
            return
        on = ft.Colors.ON_PRIMARY_CONTAINER
        crumbs = " › ".join([r.root.name or str(r.root), *r.parts])
        details = f"Depth {r.depth}"
        if r.candidates is not None:
            details += f" · 1 of {r.candidates:,} folders" + (" (stopped early: huge tree)" if r.partial else "")
        else:
            details += f" · {r.scanned:,} folders checked"
        path = str(r.path)
        result_box.content = ft.Container(ft.Column([
            ft.Row([ft.Icon(ft.Icons.FOLDER, color=on, size=30),
                    ft.Text(r.name, size=24, weight=ft.FontWeight.BOLD, color=on, expand=True, selectable=True)],
                   spacing=10),
            ft.Text(crumbs, size=13, color=on, selectable=True),
            ft.Text(details, size=12, color=ft.Colors.with_opacity(0.75, on)),
            ft.Row([ft.FilledButton("Open", icon=ft.Icons.OPEN_IN_NEW, on_click=opener(path)),
                    ft.FilledTonalButton("Copy path", icon=ft.Icons.COPY, on_click=copier(path)),
                    ft.OutlinedButton("Again", icon=ft.Icons.REFRESH, on_click=do_pick)], wrap=True, spacing=8),
        ], spacing=8), padding=18, border_radius=12, bgcolor=ft.Colors.PRIMARY_CONTAINER)

    async def do_pick(e=None):
        if state["busy"]:
            return
        root = settings["root"]
        if not root:
            await choose_folder(None)
            return
        if not await storage_allowed():
            return
        opts = build_options()
        cancel = threading.Event()
        job_picker = core.Picker(opts, cancel)
        state.update(busy=True, cancel=cancel, error=None)
        refresh()
        started = time.monotonic()
        job = asyncio.create_task(asyncio.to_thread(job_picker.pick, Path(root)))
        while not job.done():
            busy_text.value = ("Stopping... " if cancel.is_set() else "Digging... ") + \
                              f"{job_picker.scanned:,} folders checked"
            page.update()
            await asyncio.sleep(0.15)
        wait = MIN_SPIN - (time.monotonic() - started)
        if wait > 0:
            await asyncio.sleep(wait)
        try:
            r = job.result()
            state["result"], state["error"] = r, None
            core.add_to_history(settings, r.path)
            save()
        except core.Cancelled:
            state["error"] = "Stopped."
            state["result"] = None
        except core.PickError as ex:
            state["result"], state["error"] = None, str(ex)
        except Exception as ex:   # noqa: BLE001 - show anything unexpected instead of dying silently
            state["result"], state["error"] = None, f"Something went wrong: {type(ex).__name__}: {ex}"
        state["busy"] = False
        show_result()
        show_history()
        refresh()

    def stop(e):
        if state["cancel"] is not None:
            state["cancel"].set()

    pick_btn.on_click = do_pick
    stop_btn.on_click = stop

    # ---------------- Recent picks ----------------
    history_col = ft.Column(spacing=0)
    history_card = ft.Card(ft.Container(history_col, padding=ft.Padding.symmetric(vertical=4)))

    def clear_history(e):
        settings["history"] = []
        save()
        show_history()
        page.update()

    history_head = ft.Row([ft.Text("Recent picks", size=16, weight=ft.FontWeight.W_600, expand=True),
                           ft.TextButton("Clear", on_click=clear_history)])

    def show_history():
        hist = settings.get("history") or []
        history_head.visible = history_card.visible = bool(hist)
        history_col.controls = [
            ft.ListTile(leading=ft.Icon(ft.Icons.HISTORY), dense=True,
                        title=ft.Text(Path(h).name or h, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                        subtitle=ft.Text(str(Path(h).parent), size=11, max_lines=1,
                                         overflow=ft.TextOverflow.ELLIPSIS),
                        on_click=opener(h),
                        trailing=ft.IconButton(ft.Icons.COPY, icon_size=18, tooltip="Copy path",
                                               on_click=copier(h)))
            for h in hist]

    # ---------------- Updates ----------------
    def version_label(name: Optional[str], sha: Optional[str]) -> str:
        if name and sha:
            return f"{name}  ({sha[:7]})"
        return name or (f"commit {sha[:7]}" if sha else "unknown")

    async def check_updates(e):
        """The only moment the app asks GitHub anything: when this button is pressed."""
        msg = ft.Text("Checking GitHub for the latest version...")
        status = ft.Text("", weight=ft.FontWeight.W_600)
        actions = [ft.TextButton("Close", on_click=lambda ev: page.pop_dialog())]
        dlg = ft.AlertDialog(modal=True, title=ft.Text("Updates"),
                             content=ft.Column([msg, status], tight=True, spacing=10, width=dlg_w), actions=actions)
        page.show_dialog(dlg)
        try:
            info = await asyncio.to_thread(updater.check)
        except updater.UpdateError as ex:
            msg.value = f"This version: {updater.describe_local()}\n\nCould not check for updates: {ex}"
            page.update()
            return
        msg.value = (f"This version:   {version_label(info.local_name, info.local)}\n"
                     f"Latest version: {version_label(info.remote_name, info.remote)}"
                     + (f", released {info.remote_date[:10]}" if info.remote_date else "")
                     + (f"\nWhat's new: {info.remote_message}" if info.remote_message else ""))
        version_text.value = f"Version {info.local_name or updater.describe_local()} · latest {info.remote_name}"
        if info.up_to_date:
            status.value, status.color = (
                ("This copy is newer than the latest release: it has changes that are not released yet.",
                 ft.Colors.ON_SURFACE_VARIANT) if info.local_ahead else
                ("You have the latest version.", ft.Colors.GREEN_700))
            page.update()
            return
        status.value, status.color = "An update is available. Update now?", ft.Colors.ORANGE_800

        if info.download_url:          # Android: Android itself installs the new APK
            async def get_apk(ev):
                await ft.UrlLauncher().launch_url(info.download_url, mode=ft.LaunchMode.EXTERNAL_APPLICATION)
                msg.value += ("\n\nThe download has started in your browser. Open it when it finishes and tap "
                              "Update. (The first time, Android asks you to allow installs from your browser.) "
                              "Your settings are kept.")
                page.update()
            dlg.actions = [ft.TextButton("Not now", on_click=lambda ev: page.pop_dialog()),
                           ft.FilledButton(f"Download {info.remote_name}", icon=ft.Icons.DOWNLOAD, on_click=get_apk)]
            page.update()
            return

        async def do_update(ev):
            install.disabled = True
            msg.value += "\n\nInstalling..."
            page.update()
            try:
                result = await asyncio.to_thread(updater.apply, info)
                msg.value = f"{result}\n\nRestart the app to use the new version."
                dlg.actions = [ft.FilledButton("Restart now", icon=ft.Icons.RESTART_ALT,
                                               on_click=lambda ev: updater.restart()), *actions]
            except updater.UpdateError as ex:
                msg.value = f"Update failed, nothing was changed: {ex}"
            page.update()

        install = ft.FilledButton(f"Update to {info.remote_name}", icon=ft.Icons.DOWNLOAD, on_click=do_update)
        dlg.actions = [ft.TextButton("Not now", on_click=lambda ev: page.pop_dialog()), install]
        page.update()

    update_btn = ft.TextButton("Check for updates", icon=ft.Icons.SYSTEM_UPDATE, on_click=check_updates)

    # ---------------- state -> controls ----------------
    def refresh():
        busy = state["busy"]
        for c in (choose_btn, folder_field, mode_btn, slider, cb_hidden, update_btn):
            c.disabled = busy
        pick_btn.visible = not busy
        stop_btn.visible = busy_bar.visible = busy_text.visible = busy
        if busy:
            busy_bar.value = None
        page.update()

    # ---------------- Layout ----------------
    title_col = ft.Column([ft.Text(APP_TITLE, size=20 if mobile else 22, weight=ft.FontWeight.BOLD),
                           ft.Text("Digs up a random subfolder for you.", size=12,
                                   color=ft.Colors.ON_SURFACE_VARIANT)], spacing=0, expand=True)
    # This copy's version, read locally (no network). The latest version is shown after "Check for updates".
    version_text = ft.Text(f"Version {updater.describe_local()}", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
    icon = ft.Image(src="icon.png", width=44 if mobile else 48, height=44 if mobile else 48)
    if mobile:      # narrow screen: stack what sits side by side on the PC
        header = ft.Column([ft.Row([icon, title_col]), ft.Row([version_text, update_btn], wrap=True,
                                                              alignment=ft.MainAxisAlignment.SPACE_BETWEEN)], spacing=2)
        folder_row = ft.Column([ft.Row([folder_field]), choose_btn], spacing=8)
    else:
        header = ft.Row([icon, title_col, ft.Column([version_text, update_btn], spacing=0,
                                                    horizontal_alignment=ft.CrossAxisAlignment.END)])
        folder_row = ft.Row([folder_field, choose_btn])

    page.add(ft.SafeArea(ft.Column([
        header,
        section(1, "Parent folder", ft.Column([folder_row, folder_info], spacing=6)),
        section(2, "How deep", ft.Column([
            ft.Row([mode_btn], scroll=ft.ScrollMode.AUTO) if mobile else mode_btn,
            mode_help,
            ft.Row([depth_label, depth_value], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            slider, cb_hidden], spacing=6)),
        section(3, "Pick", ft.Column([ft.Row([pick_btn, stop_btn]), busy_bar, busy_text, result_box], spacing=10)),
        history_head, history_card,
    ], spacing=12, scroll=ft.ScrollMode.AUTO, expand=True), expand=True))

    if settings["root"]:
        folder_field.value = settings["root"]
    sync_depth_controls()
    show_result()
    show_history()
    refresh()
    # `python app.py "D:\folder"` opens with that folder selected.
    start = sys.argv[1] if len(sys.argv) > 1 and Path(sys.argv[1]).is_dir() else settings["root"]
    if start and Path(start).is_dir():
        page.run_task(set_root, start)

if __name__ == "__main__":
    ft.run(main, assets_dir=str(ASSETS))
