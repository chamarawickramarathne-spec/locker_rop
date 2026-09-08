# AGENTS_PLAN.md — Locker Pro

## Completed
- Mod [11] — Prevent Re-lock + Preserve File Timestamps (2026-09-08)

## Pending

### Mod [11] — Prevent Re-lock + Preserve File Timestamps

**Status:** PLANNED (not started)

**Bugs to fix:**
1. User can click Lock on an already-locked folder, causing double encryption and data corruption.
2. Every lock/unlock cycle destroys file creation, modification, and access timestamps.

---

#### Bug A: Re-locking Already Locked Folders

**Root cause:** No pre-check for lock state before encrypting.

**Fix:** Add `is_folder_locked()` helper that checks for `.locker_names` existence.

**Changes in `folder_locker_gui.py`:**
- Add `is_folder_locked(folder_path)` after line 68 — returns `True` if `.locker_names` exists in folder.
- `start_lock_thread()` (line 978): if already locked, show notification and return early.
- `start_unlock_thread()` (line 1041): if not locked, show notification and return early.

**Changes in `secure_lock.py`:**
- Add same `is_folder_locked()` helper after line 43.
- `encrypt_folder()` (line 205): if already locked, print message and return.
- `decrypt_folder()` (line 227): if not locked, print message and return.

---

#### Bug B: File Metadata Loss

**Root cause:** `open(path, 'wb')` in `encrypt_file()` and `decrypt_file()` calls `CreateFileW` with `CREATE_ALWAYS` on Windows, which resets creation time, modification time, and access time.

**Fix:** Save NTFS timestamps via `GetFileTime` before writing, restore via `SetFileTime` after writing. The app already uses `ctypes.windll.kernel32` for hidden attributes — same approach.

**Changes in `folder_locker_gui.py`:**
- Add `from ctypes import wintimes` to imports (line 6).
- Add `get_file_timestamps(file_path)` — calls `CreateFileW` + `GetFileTime`, returns `(FILETIME, FILETIME, FILETIME)` tuple or `None`.
- Add `set_file_timestamps(file_path, timestamps)` — calls `CreateFileW` + `SetFileTime`.
- `encrypt_file()` (line 99): save timestamps before write, restore in `finally` block.
- `decrypt_file()` (line 112): save timestamps before write, restore in `finally` block.

**Changes in `secure_lock.py`:**
- Add `from ctypes import wintimes` to imports (line 3).
- Add same `get_file_timestamps()` + `set_file_timestamps()` helpers.
- `encrypt_file()` (line 56): save timestamps before write, restore in `finally`.
- `decrypt_file()` (line 78): save timestamps before write, restore in `finally`.

---

#### Edge Cases
- `.locker_names` exists but folder partially locked (crash): treated as "already locked" — safe default.
- `.locker_names` corrupted: existence check passes, decrypt fails with error — existing behavior.
- Hidden attribute on unrelated folder: not used for detection — only `.locker_names` matters.
- Timestamps preserved per-file, so nested structures work correctly.

#### After Implementation
- Rebuild exe.
- Update AGENTS.md with Mod [11] details.
- Update `medial_support.txt`.
- Audit for security issues.
