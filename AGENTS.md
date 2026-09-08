# Locker Pro — AGENTS.md (App Modification Memory)

## App Info
- **Name:** Locker Pro
- **Entry point:** `folder_locker_gui.py`
- **Core module:** `secure_lock.py` (CLI variant)
- **Update module:** `update_checker.py`
- **Current version:** 1.0.2 (Git tag: `v1.0.2`)
- **Repository:** https://github.com/chamarawickramarathne-spec/locker_rop
- **Update delivery:** GitHub Releases (git tags) — auto-check on launch + manual button
- **Encryption:** AES-256-GCM (PBKDF2-SHA256, 100k iters) with Fernet fallback
- **Python:** 3.14.6  |  **PyInstaller:** 6.21.0
- **Build:** `python -m PyInstaller folder_locker_gui.spec --clean`
- **Output:** `dist/Locker Pro.exe`

## Build Rules (from global instructions)
- Windows app: build exe after every modification.
- Keep CHANGELOG.md and this file in sync with every mod.
- After every modification rebuild `medial_support.txt` (marketing set).
- Single-instance mutex: `Local\LockerPro_SingleInstance`.
- Log file: `locker_pro.log` beside the executable.

## Modification History
### Mod [10] — Update Button Moved to Header (2026-08-08) — released as v1.0.2
- "🔄 Check for Updates" moved from the right panel (below Shell Integration) to the header, directly under the "Secure Your Files" subtitle.
- Smaller button (font 9, height 22) to fit the title area.

### Mod [11] — Prevent Re-lock + Preserve File Timestamps (2026-09-08)
- **Bug A fix:** `is_folder_locked()` helper checks `.locker_names` existence before lock/unlock.
- GUI: `start_lock_thread()` shows "already locked" warning and returns early.
- GUI: `start_unlock_thread()` shows "not locked" warning and returns early.
- CLI: `encrypt_folder()` / `decrypt_folder()` print message and return if wrong state.
- **Bug B fix:** NTFS timestamps saved via `GetFileTime` before write, restored via `SetFileTime` after.
- Helpers: `get_file_timestamps()` / `set_file_timestamps()` in both `folder_locker_gui.py` and `secure_lock.py`.
- `encrypt_file()` / `decrypt_file()` in both files now preserve creation, access, and write timestamps.

### Mod [9] — Brand New App Icon + media/ Folder (2026-08-08) — released as v1.0.1
- Generated `media/app_icon.ico` (16–256px) and `media/app_logo.png` (1024px) programmatically: navy rounded tile, blue→cyan gradient padlock, metallic shackle, keyhole, glow + gloss (palette from COLORS).
- PyInstaller spec now embeds the icon (`icon='media/app_icon.ico'`); exe no longer uses the default bootloader icon.
- `2607132059.jpeg` moved to `media/` (global rule: all media in `media/`). Spec `datas` + GUI logo loader updated with fallback chain.

### Mod [8] — v1.0.0 · Git-Based Auto-Update (2026-08-08)
- New `update_checker.py`: APP_VERSION, GitHub `releases/latest` check, semver compare, `urllib` download with progress, elevated `updater.bat` (kill → swap exe → relaunch → self-delete).
- GUI: version shown in subtitle; "Check for Updates" button; silent auto-check ~1.5s after launch; update dialog with release notes + progress bar.
- Git repo initialized, tagged `v1.0.0`, pushed; exe attached to GitHub Release.

### Mod [7] — Backward Compatibility: Fernet → AESGCM Fallback (2026-07-31)
- `decrypt_file()` / `restore_names_for_unlock()` try AESGCM first, fall back to Fernet.
- Imports added: `base64`, `cryptography.fernet.Fernet`. Same KDF for both formats.

### Mod [6] — Crash Recovery (2026-07-30)
- State file `.locker_state` inside target folder; written on start, updated per file, deleted on success.
- `write_state_file()` / `read_state_file()` / `delete_state_file()`.

### Mod [5] — Selective File Locking (2026-07-30)
- Optional per-file selection; only selected files encrypted/renamed; folder not hidden in selective mode.
- Mapping entries gained `"locked": true` field.

### Mod [4] — Windows Shell Integration (2026-07-30)
- Context-menu entries under `HKCR\Directory\shell\LockerProLock` / `LockerProUnlock`.
- CLI args: `--install-shell`, `--remove-shell`, `--lock`, `--unlock`. Elevated via `ShellExecuteW(runas)`.

### Mod [3] — Drag-and-Drop + Browse Button (2026-07-30, REMOVED in mod 0)
- `tkinterdnd2` optional support; browse via `filedialog`. Both removed later.

### Mod [2] — Audit Logging (2026-07-30)
- `locker_pro.log`; event types LOCK/UNLOCK/.../COOLDOWN/RECOVERY.

### Mod [1] — AES-256 Encryption Upgrade (2026-07-30)
- Fernet (AES-128) → AESGCM (AES-256-GCM). New file format `salt(16)+nonce(12)+ciphertext`. BREAKING for old locks (mitigated by mod 7).

### Mod [0] — UI Cleanup (2026-07-30)
- Removed: Recent Folders, Browse button, Drag-and-Drop, history/recovery dialogs.

## Notes
- Media lives in `media/` (`app_icon.ico` for exe, `app_logo.png` + `2607132059.jpeg` bundled via spec `datas` and loaded by the GUI).
- Backup files, test folders, and `Locker Pro - Sell/` are git-ignored.
- **Env note (2026-09-08):** the default `python` (C:\Python314) was missing `customtkinter` + `PIL`; PyInstaller builds silently skipped them (warn file: "missing module named customtkinter") producing a broken exe. Installed `python -m pip install customtkinter pillow` and rebuilt. Always check `warn-*.txt` for "missing module named" of app deps after building. The full dev env also exists at `py -3.14` (pythoncore-3.14-64).
