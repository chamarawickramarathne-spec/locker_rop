import os
import json
import ctypes
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import base64
from cryptography.fernet import Fernet

# Windows Hidden Attribute Helpers
def is_path_hidden(path):
    try:
        attrs = ctypes.windll.kernel32.GetFileAttributesW(str(path))
        return attrs != -1 and bool(attrs & 0x02)
    except Exception:
        return False

def set_path_hidden(path, hidden=True):
    try:
        attrs = ctypes.windll.kernel32.GetFileAttributesW(str(path))
        if attrs == -1:
            return
        if hidden:
            attrs |= 0x02
        else:
            attrs &= ~0x02
        ctypes.windll.kernel32.SetFileAttributesW(str(path), attrs)
    except Exception:
        pass

def ensure_path_accessible(path):
    if is_path_hidden(path):
        set_path_hidden(path, hidden=False)
        return True
    return False

def restore_path_hidden(path, was_hidden):
    if was_hidden:
        set_path_hidden(path, hidden=True)

def set_folder_and_subfolders_hidden(folder_path, hidden=True):
    for root, dirs, _ in os.walk(folder_path, onerror=lambda e: None):
        set_path_hidden(root, hidden=hidden)

# 1. PIN එකෙන් Key එකක් හදන කොටස
def generate_key_from_pin(pin: str, salt: bytes) -> bytes:
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=100000,
    )
    return kdf.derive(pin.encode())

# 2. තනි ෆයිල් එකක් Lock කරන කොටස
def encrypt_file(file_path, pin):
    was_hidden = ensure_path_accessible(file_path)
    timestamps = get_file_timestamps(file_path)
    try:
        salt = os.urandom(16)
        key = generate_key_from_pin(pin, salt)
        aesgcm = AESGCM(key)
        nonce = os.urandom(12)

        with open(file_path, 'rb') as f:
            data = f.read()

        ciphertext = aesgcm.encrypt(nonce, data, None)

        with open(file_path, 'wb') as f:
            f.write(salt + nonce + ciphertext)
        print(f"🔒 Locked: {file_path}")
    except Exception as e:
        print(f"❌ {file_path} Lock කිරීමට නොහැකි වුණා: {e}")
    finally:
        set_file_timestamps(file_path, timestamps)
        restore_path_hidden(file_path, was_hidden)

# 3. තනි ෆයිල් එකක් Unlock කරන කොටස
def decrypt_file(file_path, pin):
    was_hidden = ensure_path_accessible(file_path)
    timestamps = get_file_timestamps(file_path)
    try:
        with open(file_path, 'rb') as f:
            file_data = f.read()

        salt = file_data[:16]
        key_raw = generate_key_from_pin(pin, salt)

        try:
            nonce = file_data[16:28]
            ciphertext = file_data[28:]
            aesgcm = AESGCM(key_raw)
            decrypted_data = aesgcm.decrypt(nonce, ciphertext, None)
        except Exception:
            key_b64 = base64.urlsafe_b64encode(key_raw)
            fernet = Fernet(key_b64)
            decrypted_data = fernet.decrypt(file_data[16:])

        with open(file_path, 'wb') as f:
            f.write(decrypted_data)
        print(f"🔓 Unlocked: {file_path}")
    except Exception:
        print(f"❌ Wrong PIN or Corrupted file: {file_path}")
    finally:
        set_file_timestamps(file_path, timestamps)
        restore_path_hidden(file_path, was_hidden)

MAP_FILENAME = ".locker_names"

# --- Lock-State Detection ---
def is_folder_locked(folder_path):
    return os.path.exists(os.path.join(folder_path, MAP_FILENAME))

# --- NTFS Timestamp Preservation ---
GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
FILE_ATTRIBUTE_NORMAL = 0x80
OPEN_EXISTING = 3
OPEN_ALWAYS = 4

def get_file_timestamps(file_path):
    try:
        h = ctypes.windll.kernel32.CreateFileW(
            str(file_path), GENERIC_READ, FILE_SHARE_READ, None,
            OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, None
        )
        if h == -1:
            return None
        ct = ctypes.wintypes.FILETIME()
        at = ctypes.wintypes.FILETIME()
        wt = ctypes.wintypes.FILETIME()
        result = ctypes.windll.kernel32.GetFileTime(h, ctypes.byref(ct), ctypes.byref(at), ctypes.byref(wt))
        ctypes.windll.kernel32.CloseHandle(h)
        if result:
            return (ct, at, wt)
    except Exception:
        pass
    return None

def set_file_timestamps(file_path, timestamps):
    if not timestamps:
        return
    try:
        h = ctypes.windll.kernel32.CreateFileW(
            str(file_path), GENERIC_WRITE, 0, None,
            OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, None
        )
        if h == -1:
            return
        ct, at, wt = timestamps
        ctypes.windll.kernel32.SetFileTime(h, ctypes.byref(ct), ctypes.byref(at), ctypes.byref(wt))
        ctypes.windll.kernel32.CloseHandle(h)
    except Exception:
        pass

def rename_items_for_lock(folder_path, pin, selected_paths=None):
    all_items = []
    for root, dirs, files in os.walk(folder_path, topdown=False):
        for f in files:
            fp = os.path.join(root, f)
            if f == MAP_FILENAME or f == os.path.basename(__file__):
                continue
            rel = os.path.relpath(fp, folder_path)
            if selected_paths is not None and rel not in selected_paths:
                continue
            all_items.append(("file", rel, fp))
        if selected_paths is None:
            for d in dirs:
                dp = os.path.join(root, d)
                all_items.append(("dir", os.path.relpath(dp, folder_path), dp))

    mapping = []
    counter = 0
    for item_type, old_rel, full_path in all_items:
        counter += 1
        prefix = "f" if item_type == "file" else "d"
        new_name = f"{prefix}_{counter:06d}"
        parent = os.path.dirname(full_path)
        new_full = os.path.join(parent, new_name)
        parent_rel = os.path.relpath(parent, folder_path)
        os.rename(full_path, new_full)
        mapping.append({"new": new_name, "old_rel": old_rel, "type": item_type, "parent_rel": parent_rel if parent_rel != "." else "", "locked": True})

    salt = os.urandom(16)
    key = generate_key_from_pin(pin, salt)
    aesgcm = AESGCM(key)
    nonce = os.urandom(12)
    encrypted = aesgcm.encrypt(nonce, json.dumps(mapping).encode(), None)
    map_path = os.path.join(folder_path, MAP_FILENAME)
    with open(map_path, 'wb') as f:
        f.write(salt + nonce + encrypted)

def restore_names_for_unlock(folder_path, pin):
    map_path = os.path.join(folder_path, MAP_FILENAME)
    if not os.path.exists(map_path):
        return

    with open(map_path, 'rb') as f:
        data = f.read()
    salt = data[:16]
    key = generate_key_from_pin(pin, salt)
    try:
        nonce = data[16:28]
        ciphertext = data[28:]
        aesgcm = AESGCM(key)
        mapping = json.loads(aesgcm.decrypt(nonce, ciphertext, None).decode())
    except Exception:
        key_b64 = base64.urlsafe_b64encode(key)
        fernet = Fernet(key_b64)
        mapping = json.loads(fernet.decrypt(data[16:]).decode())

    entry_by_old = {e["old_rel"]: e for e in mapping}

    current_name = {}
    for e in mapping:
        if e["type"] == "dir":
            current_name[e["old_rel"]] = e["new"]

    def get_current_full_path(old_rel):
        entry = entry_by_old.get(old_rel)
        if not entry:
            return os.path.join(folder_path, old_rel)
        parent_old = entry["parent_rel"]
        if parent_old == "":
            return os.path.join(folder_path, current_name.get(old_rel, entry["new"]))
        return os.path.join(get_current_full_path(parent_old), current_name.get(old_rel, entry["new"]))

    locked_entries = [e for e in mapping if e.get("locked", True)]
    locked_files = [e["old_rel"] for e in locked_entries if e["type"] == "file"]
    dirs = sorted([e for e in locked_entries if e["type"] == "dir"], key=lambda e: e["old_rel"].count(os.sep))
    for entry in dirs:
        old_rel = entry["old_rel"]
        cur = get_current_full_path(old_rel)
        tgt = os.path.join(folder_path, old_rel)
        if os.path.exists(cur) and cur != tgt:
            os.rename(cur, tgt)
        current_name[old_rel] = os.path.basename(old_rel)

    for entry in [e for e in locked_entries if e["type"] == "file"]:
        old_rel = entry["old_rel"]
        parent_old = entry["parent_rel"]
        if parent_old == "":
            cur = os.path.join(folder_path, entry["new"])
        else:
            cur = os.path.join(get_current_full_path(parent_old), entry["new"])
        tgt = os.path.join(folder_path, old_rel)
        if os.path.exists(cur) and cur != tgt:
            os.rename(cur, tgt)

    os.remove(map_path)
    return locked_files

# 4. 🌟 මුළු ෆෝල්ඩරයම එක පාර Lock කරන Function එක
def encrypt_folder(folder_path, pin):
    if not os.path.exists(folder_path):
        print("❌ මෙවැනි ෆෝල්ඩරයක් සොයාගත නොහැක!")
        return
    if is_folder_locked(folder_path):
        print("❌ මෙම ෆෝල්ඩරය දැනටමත් Lock කර ඇත!")
        return

    print("\n--- ෆෝල්ඩරය Lock කිරීම ආරම්භ කලා ---")
    # os.walk මඟින් ෆෝල්ඩරය ඇතුළේ ඇති සියලුම ෆයිල්ස් එකින් එක ලබා ගනී
    for root, dirs, files in os.walk(folder_path, onerror=lambda e: None):
        for file in files:
            # ෆයිල් එකේ සම්පූර්ණ පරිගණක ලිපිනය (Full Path) සාදා ගැනීම
            full_path = os.path.join(root, file)
            
            # ආරක්ෂාව සඳහා මේ python script එකම Lock වීම වැළැක්වීම
            if file == os.path.basename(__file__):
                continue
                
            encrypt_file(full_path, pin)
    set_folder_and_subfolders_hidden(folder_path, hidden=True)
    rename_items_for_lock(folder_path, pin)
    print("--- සියල්ල සාර්ථකව Lock කර අවසන්! (Names encrypted) ---")

# 5. 🌟 මුළු ෆෝල්ඩරයම එක පාර Unlock කරන Function එක
def decrypt_folder(folder_path, pin):
    if not os.path.exists(folder_path):
        print("❌ මෙවැනි ෆෝල්ඩරයක් සොයාගත නොහැක!")
        return
    if not is_folder_locked(folder_path):
        print("❌ මෙම ෆෝල්ඩරය Lock කර නැත!")
        return

    print("\n--- ෆෝල්ඩරය Unlock කිරීම ආරම්භ කලා ---")
    restore_names_for_unlock(folder_path, pin)
    for root, dirs, files in os.walk(folder_path, onerror=lambda e: None):
        for file in files:
            full_path = os.path.join(root, file)
            
            if file == os.path.basename(__file__):
                continue
                
            decrypt_file(full_path, pin)
    print("--- සියල්ල සාර්ථකව Unlock කර අවසන්! ---")

# --- ඇප් එක ක්‍රියාත්මක වන කොටස ---
if __name__ == "__main__":
    print("=== Folder Locker පද්ධතිය ===")
    
    target_folder = input("ඔයාට Lock/Unlock කරන්න ඕන Folder එකේ Path එක දෙන්න: ")
    choice = input("ඔයාට කරන්න ඕන මොකක්ද? (1 - Lock කරන්න / 2 - Unlock කරන්න): ")
    pin = input("ඔයාගේ රහස් PIN එක ඇතුළත් කරන්න: ")
    
    if choice == "1":
        encrypt_folder(target_folder, pin)
    elif choice == "2":
        decrypt_folder(target_folder, pin)
    else:
        print("❌ වැරදි තේරීමක්!")
