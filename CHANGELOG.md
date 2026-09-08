# Locker Pro - Development Memory

## Build Info
- Last build date: 2026-09-08
- Build status: ✅ Successful (PyInstaller 6.21.0)
- Python version: 3.14
- Entry point: `folder_locker_gui.py`
- PyInstaller spec: `folder_locker_gui.spec`
- Output: `dist/Locker Pro.exe`

---

## Prevent Re-lock + Preserve Timestamps (2026-09-08) — released as v1.0.3
### [11] Re-lock Prevention + File Timestamp Preservation
**Files changed:** `folder_locker_gui.py`, `secure_lock.py`, `update_checker.py`, `folder_locker_gui.spec`, `medial_support.txt`, `AGENTS_PLAN.md`

**Bug A — Re-locking already-locked folders:**
- Added `is_folder_locked()` helper (checks for `.locker_names` existence) in both `folder_locker_gui.py` and `secure_lock.py`.
- GUI: `start_lock_thread()` shows "already locked" warning and returns early; `start_unlock_thread()` shows "not locked" warning and returns early.
- CLI: `encrypt_folder()` / `decrypt_folder()` print a message and return if the lock state is wrong.

**Bug B — File metadata loss:**
- `open(path, 'wb')` resets creation/modification/access times on Windows (CREATE_ALWAYS). NTFS timestamps are now saved via `GetFileTime` before writing and restored via `SetFileTime` after writing.
- Added `get_file_timestamps()` / `set_file_timestamps()` Win32 helpers (same `ctypes.windll.kernel32` approach as the hidden-attribute helpers) in both files.
- `encrypt_file()` / `decrypt_file()` in both files restore timestamps in a `finally` block.

**Other:**
- Version bumped to **1.0.3** in `update_checker.py`.
- Removed `media/2607132059.jpeg` reference from `folder_locker_gui.spec` (file no longer exists) — spec `datas` now bundles only `media/app_logo.png`.
- Env fix recorded in `AGENTS.md`: default `python` (C:\Python314) was missing `customtkinter` + `PIL`, causing PyInstaller to silently skip them (warn file: "missing module named customtkinter"). Installed via pip and rebuilt; check `warn-*.txt` for app deps after building.
- EXE rebuilt: `python -m PyInstaller folder_locker_gui.spec --clean`

---

## UI Adjustment (2026-08-08) — released as v1.0.2
### [10] Update Button Moved to Header
**Files changed:** `folder_locker_gui.py`

- The "🔄 Check for Updates" button was removed from the right panel (where it sat below Shell Integration) and moved to the header area, directly under the "Secure Your Files • v1.0.1" subtitle.
- Resized to fit the title area (font size 9, height 22, corner radius 7).
- Update dialog/state initialization and the 1.5s silent auto-check moved along with the button.

---

## New App Icon (2026-08-08) — released as v1.0.1
### [9] Brand New App Icon + media/ Folder
**Files changed:** `folder_locker_gui.py`, `folder_locker_gui.spec`, `2607132059.jpeg` (moved)

**What changed:**
- Replaced the default PyInstaller bootloader icon and the old in-app logo with a custom, programmatically rendered icon matching the app's COLORS palette:
  - Dark navy rounded-square tile with a vertical gradient and a soft blue glow.
  - Blue→cyan gradient padlock body, metallic silver-blue shackle with gloss highlight, navy keyhole.
- New files in `media/`:
  - `app_icon.ico` — multi-resolution (16, 24, 32, 48, 64, 128, 256 px) embedded into `dist/Locker Pro.exe` via spec `icon=`.
  - `app_logo.png` — 1024 px in-app logo.
  - `app_icon_256.png` — 256 px preview.
- `2607132059.jpeg` moved to `media/` (global rule: all media files in a `media/` folder). Spec `datas` now bundles `media/app_logo.png` + `media/2607132059.jpeg`; GUI `load_application_logo()` loads `media/app_logo.png` first, falls back to the jpeg, then the 🔒 emoji.
- `folder_locker_gui.spec` now passes `icon='media/app_icon.ico'` to the EXE step.

**Build note:** Rebuilt with `python -m PyInstaller folder_locker_gui.spec --clean`; log confirmed `Copying icon to EXE`.
---

## Update Feature (2026-08-08) — v1.0.0
### [8] Git-Based Auto-Update
**Files changed:** `folder_locker_gui.py`, `update_checker.py` (new)

**Goal:** Desktop app must ship with a self-update mechanism delivered through Git (GitHub Releases).

**New module `update_checker.py`:**
- `APP_VERSION = "1.0.0"`, `GITHUB_REPO = "chamarawickramarathne-spec/locker_rop"`
- `check_for_update()` — queries `https://api.github.com/repos/{repo}/releases/latest`, strips the `v` prefix from `tag_name`, compares against `APP_VERSION` via dotted semver (`is_newer()`), and returns `{version, url, notes}` for the newest `.exe` release asset. Returns `None` on 404 / no newer release / network failure.
- `download_update(url, dest, progress_cb)` — streams the release `.exe` to a temp file using `urllib` (stdlib only, no new build deps), reporting download progress.
- `apply_update(new_exe)` — copies the downloaded exe to `Locker Pro_update.exe` next to the running app, writes `%TEMP%\locker_pro_updater.bat` (taskkill → wait for exit → `del` old exe → `move` new exe in → relaunch → self-delete), and spawns it elevated via `ShellExecuteW(runas)`. Solves the "cannot replace a running exe" problem without compiling a second helper binary.

**GUI changes (`folder_locker_gui.py`):**
- Version shown in header subtitle: `Secure Your Files • v1.0.0`
- New "🔄 Check for Updates" button in the right panel (under Shell Integration).
- Silent auto-check runs in a background thread ~1.5s after launch; a notification banner + update dialog appear only when a newer version exists.
- Update dialog (`CTkToplevel`): current → latest version, release notes in a scrollable textbox, live progress bar, status label, "Download & Install" / "Later" buttons.
- Download runs off-thread; on success `apply_update()` is called, the app announces "Restarting…" and exits so the updater can swap the exe and relaunch.
- Out-of-date/404/network failure states are handled gracefully ("You are up to date").

**Repo / release:**
- Git repository initialized in the app folder, `.gitignore` added (build/, dist/, logs, test folders, sell folder, backups).
- Committed source, tagged `v1.0.0`, pushed to `chamarawickramarathne-spec/locker_rop`.
- GitHub Release `v1.0.0` created with `dist/Locker Pro.exe` attached — this is the endpoint the app checks.

---

## Removals (2026-07-30)
### [0] Removed: Recent Folders, Browse Button, Drag-and-Drop
**Reason:** User requested cleanup to simplify the UI.

**Removed items:**
- `HISTORY_FILE` constant and `load_history()` / `save_to_history()` functions
- Recent Folders header UI (icon, title, combo box) — replaced with a plain `CTkEntry`
- Browse button (`browse_btn`, `browse_folder()` method)
- Drag-and-drop (`tkinterdnd2` import, `HAS_DND`, DnD variant of `MainApp`, `_setup_drag_drop()`, `_on_drop()`)
- `refresh_history_dropdown()` method and its calls
- `check_recovery()` and `_show_recovery_dialog()` methods (depended on history)
- `filedialog` import (no longer used)
- Validation strings `"Select from tree or history..."` and `"Select or drag a folder..."`

**File size:** 1394 → 1206 lines (~188 lines removed)

---

## Feature Changelog

### [1] AES-256 Encryption Upgrade
**Files changed:** `folder_locker_gui.py`, `secure_lock.py`

**Before:** Used `cryptography.fernet.Fernet` which internally uses AES-128-CBC. The 32-byte key from PBKDF2 was base64-encoded and split into 16 bytes AES key + 16 bytes HMAC key.

**After:** Replaced with `cryptography.hazmat.primitives.ciphers.aead.AESGCM` for true AES-256-GCM. The 32-byte key is used directly.

**File format change:**
- Old: `salt(16) + Fernet_token`
- New: `salt(16) + nonce(12) + AESGCM_ciphertext`

**Backward compatibility:** BREAKING. Folders locked with old Fernet-based encryption cannot be unlocked with the new version. This is a version 2.0 upgrade.

**Imports removed:** `from cryptography.fernet import Fernet`, `import base64`
**Imports added:** `from cryptography.hazmat.primitives.ciphers.aead import AESGCM`

**Key functions modified:**
- `generate_key_from_pin()` — no longer base64-encodes the key
- `encrypt_file()` — uses `AESGCM(key).encrypt(nonce, data, None)` instead of `Fernet(key).encrypt(data)`
- `decrypt_file()` — reads salt(16) + nonce(12) + ciphertext, uses `AESGCM(key).decrypt(nonce, ciphertext, None)`
- `rename_items_for_lock()` — mapping encrypted with AESGCM
- `restore_names_for_unlock()` — mapping decrypted with AESGCM

---

### [2] Audit Logging
**Files changed:** `folder_locker_gui.py`

**Added:** Audit log file `locker_pro.log` stored alongside the executable via `resource_path()`.

**Log format:**
`[2026-07-30 14:30:00] EVENT | folder_path | result | details`

**Event types:** LOCK, UNLOCK, LOCK_FAIL, UNLOCK_FAIL, COOLDOWN, RECOVERY, SHELL_INSTALL, SHELL_REMOVE

**Key additions:**
- `LOG_FILE = resource_path("locker_pro.log")` — log file path constant
- `write_log(entry_type, folder_path, result, details="")` — appends one log line
- Log calls in: `bg_lock_worker()`, `bg_unlock_worker()`, `start_cooldown()`, recovery dialogs

**Imports added:** `import datetime`

---

### [3] Drag-and-Drop + Browse Button
**Files changed:** `folder_locker_gui.py`

**Browse button:** "📁 Browse" button in the right panel that opens `filedialog.askdirectory()`.

**Drag-and-drop:** Optional support via `tkinterdnd2` package (try/except import — gracefully disabled if not installed).
- `MainApp` conditionally inherits from `tkinterdnd2.TkinterDnD.TkinterDnD` mixin when available
- `drop_target_register("*")` registers the window as a drop target
- `<<Drop>>` event handler parses the dropped path and sets it as the selected folder

**Drop path parsing:** Strips `file:///` prefix and `{}` wrapping, converts `/` to `\`, handles multi-file drops (takes first path).

**Key additions:**
- `HAS_DND = True/False` flag
- `browse_folder()` method
- `_setup_drag_drop()`, `_on_drop()` methods in DnD variant of MainApp
- DnD-variant and non-DnD variant of `MainApp` class

---

### [4] Windows Shell Integration (Context Menu)
**Files changed:** `folder_locker_gui.py`

**Registry entries installed to `HKCR\Directory\shell\`:**
```
LockerProLock       → "Lock with Locker Pro"
LockerProLock\command → "exe_path" --lock "%1"
LockerProUnlock     → "Unlock with Locker Pro"
LockerProUnlock\command → "exe_path" --unlock "%1"
```

**UI buttons in right panel:**
- "⚙️ Install Shell Integration" — elevates via `ShellExecuteW(None, "runas", ...)` and runs `--install-shell`
- "🗑️ Remove Shell Integration" — elevates and runs `--remove-shell`

**CLI argument handling:**
- `--install-shell`: Calls `LockerFrame.do_install_shell()`, shows messagebox, exits
- `--remove-shell`: Calls `LockerFrame.do_remove_shell()`, shows messagebox, exits
- `--lock "path"` / `--unlock "path"`: Parsed but currently launches GUI with pre-selected folder (can be extended for silent CLI mode)

**Key additions:**
- `get_exe_path()` — resolves executable path
- `install_shell_integration()`, `remove_shell_integration()` — UI-triggered
- `run_elevated(arg)` — restarts as admin
- `do_install_shell()` — static, writes registry using `winreg`
- `do_remove_shell()` — static, removes registry keys

---

### [5] Selective File Locking
**Files changed:** `folder_locker_gui.py`, `secure_lock.py`

**UI:** "Selective Lock" checkbox + "Choose Files" button in the right panel. When checked, clicking "Choose Files" opens a modal dialog.

**Selector dialog:**
- Title: "Select Files to Lock"
- Scrollable list of all files/subfolders with checkboxes (default: all checked)
- "✅ Select All", "⬜ Deselect All", "Cancel", "🔒 Lock Selected" buttons
- On confirm, stores selected relative paths in `self.selected_files`

**Data flow:**
- `start_lock_thread()` passes `selected_paths` to `bg_lock_worker()`
- `bg_lock_worker()` only encrypts files in `selected_paths`, skips non-selected files
- In selective mode, folder is NOT hidden (non-locked files remain visible)
- `rename_items_for_lock()` accepts `selected_paths`, only renames selected files, does NOT rename directories in selective mode
- Mapping entries include `"locked": true` field

**Unlock behavior:**
- `restore_names_for_unlock()` returns list of locked files
- `bg_unlock_worker()` only decrypts files that were originally locked
- Non-locked files are skipped during decryption

**Mapping format extension:**
```json
{"new": "f_000001", "old_rel": "docs/report.pdf", "type": "file", 
 "parent_rel": "docs", "locked": true}
```

**Key function signature changes:**
- `rename_items_for_lock(folder_path, pin, selected_paths=None)`
- `restore_names_for_unlock(folder_path, pin)` — now returns `locked_files: list`

---

### [6] Crash Recovery
**Files changed:** `folder_locker_gui.py`

**State file:** `.locker_state` stored inside the folder being processed.
```json
{
  "operation": "lock",
  "started_at": "2026-07-30T14:30:00",
  "total_items": 42,
  "completed_items": 17
}
```

**State file lifecycle:**
- Written at start of lock/unlock with `completed_items=0`
- Updated after each file processed
- Deleted on successful completion

**Startup detection:**
- `check_recovery()` scans history folders for `.locker_state` files
- Called via `self.after(100, ...)` in `MainApp.__init__()` to allow UI to render first

**Recovery dialog:**
- Title: "⚠️ Interrupted Operation Detected"
- Shows folder path, operation type, progress (e.g., "LOCK (17/42 files done)")
- Two buttons: "🔄 Resume" (pre-selects folder, user enters PIN and clicks action) and "🗑️ Abort (delete state)"

**Key additions:**
- `STATE_FILENAME = ".locker_state"`
- `write_state_file()`, `read_state_file()`, `delete_state_file()` helper functions
- `check_recovery()`, `_show_recovery_dialog()` methods in LockerFrame
- Logging: `write_log("RECOVERY", ...)` on resume/abort

---

### [7] Backward Compatibility: Fernet → AESGCM Fallback (2026-07-31)
**Files changed:** `folder_locker_gui.py`, `secure_lock.py`

**Problem:** Folders encrypted with the old Fernet-based encryption (pre-2026-07-30) could not be decrypted after the AES-256-GCM upgrade. The old format used `salt(16) + Fernet_token` while the new format uses `salt(16) + nonce(12) + AESGCM_ciphertext`. Additionally, the old key was `base64(kdf_output)` while the new key is `raw kdf_output`.

**Fix:** Both `decrypt_file()` and `restore_names_for_unlock()` now attempt AESGCM decryption first, and fall back to Fernet on failure. The KDF is identical for both formats, so `base64.urlsafe_b64encode(key_raw)` reconstructs the old Fernet key.

**Detection:** Try/except — AESGCM is tried first (new format), if it raises an exception, Fernet is used as fallback (old format). No format detection overhead for the common new-format case.

**Key functions modified:**
- `decrypt_file()` — try AESGCM, fall back to Fernet
- `restore_names_for_unlock()` — same fallback for `.locker_names` mapping decryption

**Imports added:** `import base64`, `from cryptography.fernet import Fernet`

---

## Notes for Next Session
1. **UI flow:** Folder selection is now done exclusively through the directory tree (left panel) or by typing a path in the entry field. No browse button or drag-drop.
2. **Backward compat:** AES-256 upgrade breaks old locked folders. Consider migration path if needed.
3. **PyInstaller:** Standard build via `python -m PyInstaller folder_locker_gui.spec --clean`.
4. **Elevation:** Shell integration requires admin rights. Uses `ShellExecuteW` with `runas`.
5. **Log file:** Created at `locker_pro.log` next to the executable.
6. **Crash recovery:** State file (`.locker_state`) tracks progress during lock/unlock, deleted on success. No startup auto-scan; recovery relies on manually selecting the folder.
