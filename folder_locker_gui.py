import os
import sys
import json
import threading
import string
import ctypes
import datetime
import tempfile
import customtkinter as ctk
import update_checker
from tkinter import ttk
from PIL import Image, ImageDraw, ImageTk
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import base64
from cryptography.fernet import Fernet

# Force a consistent dark mode globally
ctk.set_appearance_mode("dark")

def resource_path(relative_path):
    """Get absolute path to resource, works for dev and for PyInstaller"""
    if getattr(sys, 'frozen', False):
        base_path = sys._MEIPASS
    else:
        base_path = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_path, relative_path)

# --- Windows Hidden Attribute Helpers ---
def is_path_hidden(path):
    """Check if a file or folder has the Windows HIDDEN attribute."""
    try:
        attrs = ctypes.windll.kernel32.GetFileAttributesW(str(path))
        return attrs != -1 and bool(attrs & 0x02)  # FILE_ATTRIBUTE_HIDDEN
    except Exception:
        return False

def set_path_hidden(path, hidden=True):
    """Set or clear the Windows HIDDEN attribute on a file or folder."""
    try:
        attrs = ctypes.windll.kernel32.GetFileAttributesW(str(path))
        if attrs == -1:
            return
        if hidden:
            attrs |= 0x02  # Add FILE_ATTRIBUTE_HIDDEN
        else:
            attrs &= ~0x02  # Remove FILE_ATTRIBUTE_HIDDEN
        ctypes.windll.kernel32.SetFileAttributesW(str(path), attrs)
    except Exception:
        pass

def ensure_path_accessible(path):
    """Temporarily remove HIDDEN attribute so the file can be read/written for encryption."""
    if is_path_hidden(path):
        set_path_hidden(path, hidden=False)
        return True  # Was hidden, caller should re-hide after
    return False

def restore_path_hidden(path, was_hidden):
    """Re-apply HIDDEN attribute if it was originally hidden."""
    if was_hidden:
        set_path_hidden(path, hidden=True)

def set_folder_and_subfolders_hidden(folder_path, hidden=True):
    """Set or clear HIDDEN attribute on a folder and all its subfolders."""
    for root, dirs, _ in os.walk(folder_path, onerror=lambda e: None):
        set_path_hidden(root, hidden=hidden)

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

# --- Color Theme: Matched to Logo Palette ---
# Extracted from 2607132059.jpeg: dark navy base + bright blue accents
COLORS = {
    "bg_main":       "#0c0e18",   # Deepest - matches logo darkest pixels
    "bg_panel":      "#101828",   # Panel - matches logo dark navy tones
    "bg_card":       "#182038",   # Card / input fields - logo mid-dark blues
    "bg_card_hover": "#203050",   # Hover - logo mid-tone blues
    "border":        "#283858",   # Borders - logo lighter navy tones
    "border_focus":  "#0098f0",   # Focused border - logo bright blue accent
    "accent":        "#0098f0",   # Primary accent - matches logo bright blue
    "accent_cyan":   "#00b8f0",   # Secondary accent - logo cyan highlights
    "accent_glow":   "#40b8ff",   # Lighter blue for glow effects
    "success":       "#00b87a",   # Lock button - blue-friendly teal green
    "success_hover": "#009662",   # Lock hover
    "danger":        "#e04858",   # Unlock button - warm red, complements blue
    "danger_hover":  "#c03848",   # Unlock hover
    "text_primary":  "#e8ecf4",   # Main text - soft white with blue tint
    "text_secondary":"#607898",   # Muted / label text - blue-gray
    "text_accent":   "#00b8f0",   # Accent text (status, links)
    "progress_bg":   "#182038",   # Progress bar background
    "progress_fill": "#0098f0",   # Progress bar fill - logo bright blue
    "logo_bg":       "#101020",   # Logo background - exact logo dominant color
}

# --- 1. Encryption Core Logic ---
def generate_key_from_pin(pin: str, salt: bytes) -> bytes:
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=100000)
    return kdf.derive(pin.encode())

def encrypt_file(file_path, pin):
    was_hidden = ensure_path_accessible(file_path)
    timestamps = get_file_timestamps(file_path)
    try:
        salt = os.urandom(16)
        key = generate_key_from_pin(pin, salt)
        aesgcm = AESGCM(key)
        nonce = os.urandom(12)
        with open(file_path, 'rb') as f: data = f.read()
        ciphertext = aesgcm.encrypt(nonce, data, None)
        with open(file_path, 'wb') as f: f.write(salt + nonce + ciphertext)
    finally:
        set_file_timestamps(file_path, timestamps)
        restore_path_hidden(file_path, was_hidden)

def decrypt_file(file_path, pin):
    was_hidden = ensure_path_accessible(file_path)
    timestamps = get_file_timestamps(file_path)
    try:
        with open(file_path, 'rb') as f: file_data = f.read()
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
        with open(file_path, 'wb') as f: f.write(decrypted_data)
    finally:
        set_file_timestamps(file_path, timestamps)
        restore_path_hidden(file_path, was_hidden)

MAP_FILENAME = ".locker_names"

def rename_items_for_lock(folder_path, pin):
    all_items = []
    for root, dirs, files in os.walk(folder_path, topdown=False):
        for f in files:
            fp = os.path.join(root, f)
            if f in (MAP_FILENAME, STATE_FILENAME) or f == os.path.basename(__file__):
                continue
            rel = os.path.relpath(fp, folder_path)
            all_items.append(("file", rel, fp))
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
        try:
            os.rename(full_path, new_full)
            mapping.append({"new": new_name, "old_rel": old_rel, "type": item_type, "parent_rel": parent_rel if parent_rel != "." else "", "locked": True})
        except (PermissionError, OSError):
            mapping.append({"new": os.path.basename(full_path), "old_rel": old_rel, "type": item_type, "parent_rel": parent_rel if parent_rel != "." else "", "locked": False})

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
            try:
                os.rename(cur, tgt)
                current_name[old_rel] = os.path.basename(old_rel)
            except (PermissionError, OSError):
                pass

    for entry in [e for e in locked_entries if e["type"] == "file"]:
        old_rel = entry["old_rel"]
        parent_old = entry["parent_rel"]
        if parent_old == "":
            cur = os.path.join(folder_path, entry["new"])
        else:
            cur = os.path.join(get_current_full_path(parent_old), entry["new"])
        tgt = os.path.join(folder_path, old_rel)
        if os.path.exists(cur) and cur != tgt:
            try:
                os.rename(cur, tgt)
            except (PermissionError, OSError):
                continue

    os.remove(map_path)
    return locked_files


STATE_FILENAME = ".locker_state"

def write_state_file(folder_path, operation, total_items, completed_items=0):
    try:
        state = {
            "operation": operation,
            "started_at": datetime.datetime.now().isoformat(),
            "total_items": total_items,
            "completed_items": completed_items
        }
        with open(os.path.join(folder_path, STATE_FILENAME), "w") as f:
            json.dump(state, f)
    except Exception:
        pass

def read_state_file(folder_path):
    try:
        path = os.path.join(folder_path, STATE_FILENAME)
        if os.path.exists(path):
            with open(path, "r") as f:
                return json.load(f)
    except Exception:
        pass
    return None

def delete_state_file(folder_path):
    try:
        path = os.path.join(folder_path, STATE_FILENAME)
        if os.path.exists(path):
            os.remove(path)
    except Exception:
        pass


# --- 3. Audit Log ---
LOG_FILE = resource_path("locker_pro.log")

def write_log(entry_type, folder_path, result, details=""):
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    entry = f"[{timestamp}] {entry_type} | {folder_path} | {result} | {details}\n"
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(entry)
    except Exception:
        pass


# --- 4. Folder Locker UI Panel ---
class LockerFrame(ctk.CTkFrame):
    def __init__(self, master):
        super().__init__(master, fg_color=COLORS["bg_main"], corner_radius=0)
        
        self.failed_attempts = 0
        self.cooldown_remaining = 0
        self.selected_folder = None

        # ===== TOP: Logo + Title =====
        self.header_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.header_frame.pack(fill="x", pady=(12, 0), padx=16)

        self.logo_container = ctk.CTkFrame(
            self.header_frame,
            fg_color=COLORS["logo_bg"],
            corner_radius=16,
            border_width=2,
            border_color=COLORS["accent"]
        )
        self.logo_container.pack(side="left", padx=(0, 12))
        
        self.logo_label = ctk.CTkLabel(self.logo_container, text="")
        self.logo_label.pack(padx=8, pady=8)
        self.load_application_logo()

        self.title_frame = ctk.CTkFrame(self.header_frame, fg_color="transparent")
        self.title_frame.pack(side="left", fill="y", anchor="w")

        self.title_label = ctk.CTkLabel(
            self.title_frame, text="Locker Pro",
            font=ctk.CTkFont(family="Segoe UI", size=26, weight="bold"),
            text_color=COLORS["text_primary"]
        )
        self.title_label.pack(anchor="w")

        self.subtitle_label = ctk.CTkLabel(
            self.title_frame, text=f"Secure Your Files  •  v{update_checker.APP_VERSION}",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=COLORS["accent_cyan"]
        )
        self.subtitle_label.pack(anchor="w")

        self.update_btn = ctk.CTkButton(
            self.title_frame,
            text="🔄  Check for Updates",
            fg_color=COLORS["bg_card_hover"],
            hover_color=COLORS["border"],
            text_color=COLORS["text_secondary"],
            font=ctk.CTkFont(family="Segoe UI", size=9),
            height=22,
            corner_radius=7,
            command=lambda: self.start_update_check(silent=False)
        )
        self.update_btn.pack(anchor="w", pady=(5, 0))

        self.update_dialog = None
        self.update_info = None
        self.after(1500, lambda: self.start_update_check(silent=True))

        # ===== NOTIFICATION BAR =====
        self.NOTIF_COLORS = {
            "success": {"bg": "#0a2e1a", "border": COLORS["success"], "icon": "✅"},
            "warning": {"bg": "#2e2a0a", "border": "#d4a017", "icon": "⚠️"},
            "error":   {"bg": "#2e0a0a", "border": COLORS["danger"],  "icon": "❌"},
            "info":    {"bg": "#0a1a2e", "border": COLORS["accent"],  "icon": "ℹ️"},
        }
        self.notification_timer = None

        self.notification_frame = ctk.CTkFrame(
            self, fg_color="#0a1a2e", corner_radius=0,
            border_width=0, height=0
        )
        # Don't pack yet - will be packed dynamically when needed

        self.notif_inner = ctk.CTkFrame(self.notification_frame, fg_color="transparent")
        self.notif_inner.pack(fill="x", padx=14, pady=6)

        self.notif_icon_label = ctk.CTkLabel(
            self.notif_inner, text="ℹ️",
            font=ctk.CTkFont(size=14), text_color=COLORS["accent"]
        )
        self.notif_icon_label.pack(side="left", padx=(0, 8))

        self.notif_message_label = ctk.CTkLabel(
            self.notif_inner, text="",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=COLORS["text_primary"],
            anchor="w"
        )
        self.notif_message_label.pack(side="left", fill="x", expand=True)

        self.notif_close_btn = ctk.CTkButton(
            self.notif_inner, text="✕", width=24, height=24,
            fg_color="transparent", hover_color="#2a3550",
            text_color=COLORS["text_secondary"],
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self.hide_notification
        )
        self.notif_close_btn.pack(side="right")

        # ===== MAIN SPLIT: Left Tree + Right Controls =====
        self.main_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.main_frame.pack(fill="both", expand=True, padx=14, pady=(10, 14))

        # ---------- LEFT: Directory Tree ----------
        self.left_panel = ctk.CTkFrame(
            self.main_frame,
            fg_color=COLORS["bg_card"],
            corner_radius=14,
            border_width=1,
            border_color=COLORS["border"]
        )
        self.left_panel.pack(side="left", fill="both", expand=True, padx=(0, 6))

        # Tree header
        self.tree_header = ctk.CTkFrame(self.left_panel, fg_color="transparent")
        self.tree_header.pack(fill="x", padx=12, pady=(10, 4))

        self.tree_icon = ctk.CTkLabel(
            self.tree_header, text="📂",
            font=ctk.CTkFont(size=15), text_color=COLORS["accent"]
        )
        self.tree_icon.pack(side="left")

        self.tree_title = ctk.CTkLabel(
            self.tree_header, text="  Directory Browser",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=COLORS["text_primary"]
        )
        self.tree_title.pack(side="left")

        # Selected path display
        self.selected_label = ctk.CTkLabel(
            self.left_panel,
            text="No folder selected",
            font=ctk.CTkFont(family="Segoe UI", size=10),
            text_color=COLORS["text_secondary"],
            anchor="w"
        )
        self.selected_label.pack(fill="x", padx=14, pady=(2, 4))

        # Treeview container
        self.tree_container = ctk.CTkFrame(
            self.left_panel, fg_color=COLORS["bg_panel"],
            corner_radius=10, border_width=1, border_color=COLORS["border"]
        )
        self.tree_container.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        # Build the treeview
        self.build_directory_tree()

        # Refresh button
        self.refresh_btn = ctk.CTkButton(
            self.left_panel,
            text="🔄 Refresh",
            width=90,
            height=30,
            fg_color=COLORS["bg_card_hover"],
            hover_color=COLORS["border"],
            text_color=COLORS["text_secondary"],
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            command=self.refresh_tree
        )
        self.refresh_btn.pack(padx=10, pady=(0, 10))

        # ---------- RIGHT: Controls Panel ----------
        self.right_panel = ctk.CTkFrame(
            self.main_frame,
            fg_color=COLORS["bg_card"],
            corner_radius=14,
            border_width=1,
            border_color=COLORS["border"],
            width=280
        )
        self.right_panel.pack(side="right", fill="y", padx=(6, 0))
        self.right_panel.pack_propagate(False)

        # -- Folder Path Entry --
        self.path_entry = ctk.CTkEntry(
            self.right_panel,
            placeholder_text="Select a folder from the tree",
            height=34,
            fg_color=COLORS["bg_panel"],
            border_color=COLORS["border"],
            text_color=COLORS["text_primary"],
            placeholder_text_color=COLORS["text_secondary"],
            font=ctk.CTkFont(family="Segoe UI", size=11)
        )
        self.path_entry.pack(fill="x", padx=14, pady=(14, 12))

        # -- Divider --
        self.divider1 = ctk.CTkFrame(self.right_panel, fg_color=COLORS["border"], height=1)
        self.divider1.pack(fill="x", padx=14, pady=(0, 10))

        # -- Security PIN --
        self.pin_header = ctk.CTkFrame(self.right_panel, fg_color="transparent")
        self.pin_header.pack(fill="x", padx=14, pady=(0, 4))

        self.pin_icon = ctk.CTkLabel(
            self.pin_header, text="🔑",
            font=ctk.CTkFont(size=14), text_color=COLORS["accent"]
        )
        self.pin_icon.pack(side="left")

        self.pin_title = ctk.CTkLabel(
            self.pin_header, text="  Security PIN",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=COLORS["text_primary"]
        )
        self.pin_title.pack(side="left")

        self.pin_entry = ctk.CTkEntry(
            self.right_panel,
            placeholder_text="Enter your secret PIN",
            height=36,
            show="*",
            fg_color=COLORS["bg_panel"],
            border_color=COLORS["border"],
            border_width=1,
            text_color=COLORS["text_primary"],
            placeholder_text_color=COLORS["text_secondary"],
            justify="center",
            font=ctk.CTkFont(family="Segoe UI", size=12)
        )
        self.pin_entry.pack(fill="x", padx=14, pady=(0, 12))

        # -- Divider --
        self.divider2 = ctk.CTkFrame(self.right_panel, fg_color=COLORS["border"], height=1)
        self.divider2.pack(fill="x", padx=14, pady=(0, 10))

        # -- Status --
        self.status_label = ctk.CTkLabel(
            self.right_panel, text="System: Ready",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=COLORS["text_accent"],
            anchor="w"
        )
        self.status_label.pack(fill="x", padx=14)

        self.progress_bar = ctk.CTkProgressBar(
            self.right_panel, height=5, corner_radius=3,
            fg_color=COLORS["bg_panel"],
            progress_color=COLORS["accent"]
        )
        self.progress_bar.pack(fill="x", padx=14, pady=(6, 14))
        self.progress_bar.set(0)

        # -- Action Buttons --
        self.lock_btn = ctk.CTkButton(
            self.right_panel,
            text="🔒  Lock Folder",
            fg_color=COLORS["success"],
            hover_color=COLORS["success_hover"],
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            height=40,
            corner_radius=10,
            command=self.start_lock_thread
        )
        self.lock_btn.pack(fill="x", padx=14, pady=(0, 8))

        self.unlock_btn = ctk.CTkButton(
            self.right_panel,
            text="🔓  Unlock Folder",
            fg_color=COLORS["danger"],
            hover_color=COLORS["danger_hover"],
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            height=40,
            corner_radius=10,
            command=self.start_unlock_thread
        )
        self.unlock_btn.pack(fill="x", padx=14, pady=(0, 8))

        # -- Shell Integration --
        self.shell_btn = ctk.CTkButton(
            self.right_panel,
            text="⚙️  Install Shell Integration",
            fg_color=COLORS["bg_card_hover"],
            hover_color=COLORS["border"],
            text_color=COLORS["text_secondary"],
            font=ctk.CTkFont(family="Segoe UI", size=10),
            height=26,
            corner_radius=8,
            command=self.install_shell_integration
        )
        self.shell_btn.pack(fill="x", padx=14, pady=(0, 2))

        self.shell_remove_btn = ctk.CTkButton(
            self.right_panel,
            text="🗑️  Remove Shell Integration",
            fg_color="transparent",
            hover_color=COLORS["bg_card_hover"],
            text_color=COLORS["text_secondary"],
            font=ctk.CTkFont(family="Segoe UI", size=10),
            height=22,
            corner_radius=8,
            command=self.remove_shell_integration
        )
        self.shell_remove_btn.pack(fill="x", padx=14, pady=(0, 14))

    # ===== Directory Tree Setup =====
    def build_directory_tree(self):
        """Build the ttk.Treeview with dark theme styling"""
        style = ttk.Style()
        style.theme_use("default")

        style.configure("Custom.Treeview",
            background=COLORS["bg_panel"],
            foreground=COLORS["text_primary"],
            fieldbackground=COLORS["bg_panel"],
            borderwidth=0,
            font=("Segoe UI", 10),
            rowheight=26
        )
        style.configure("Custom.Treeview.Heading",
            background=COLORS["bg_card"],
            foreground=COLORS["text_secondary"],
            font=("Segoe UI", 10, "bold"),
            borderwidth=0
        )
        style.map("Custom.Treeview",
            background=[("selected", COLORS["accent"])],
            foreground=[("selected", "#ffffff")]
        )
        style.layout("Custom.Treeview", [
            ("Custom.Treeview.treearea", {"sticky": "nswe"})
        ])

        # Scrollbar styling
        style.configure("Custom.Vertical.TScrollbar",
            background=COLORS["bg_card_hover"],
            troughcolor=COLORS["bg_panel"],
            borderwidth=0,
            arrowcolor=COLORS["text_secondary"],
            relief="flat"
        )

        self.tree_scroll = ctk.CTkScrollbar(
            self.tree_container,
            orientation="vertical",
            fg_color=COLORS["bg_panel"],
            button_color=COLORS["bg_card_hover"],
            button_hover_color=COLORS["border"]
        )
        self.tree_scroll.pack(side="right", fill="y", padx=(0, 2), pady=4)

        self.tree = ttk.Treeview(
            self.tree_container,
            style="Custom.Treeview",
            selectmode="browse",
            yscrollcommand=self.tree_scroll.set
        )
        self.tree_scroll.configure(command=self.tree.yview)
        self.tree.pack(fill="both", expand=True, padx=(4, 0), pady=4)

        self.tree.heading("#0", text="Folders", anchor="w")
        self.tree.column("#0", width=200, anchor="w")

        # Tree tags for colors
        self.tree.tag_configure("drive", foreground=COLORS["accent_cyan"])
        self.tree.tag_configure("folder", foreground=COLORS["text_primary"])

        # Populate drives
        self.populate_drives()

        # Bind double-click to select folder
        self.tree.bind("<Double-1>", self.on_tree_double_click)
        self.tree.bind("<<TreeviewSelect>>", self.on_tree_select)

    def populate_drives(self):
        """Load available drives into the tree"""
        self.tree.delete(*self.tree.get_children())
        
        # Add drives (C:, D:, etc.)
        for drive_letter in string.ascii_uppercase:
            drive_path = f"{drive_letter}:\\"
            if os.path.exists(drive_path):
                node = self.tree.insert(
                    "", "end", text=f"  💾  {drive_path}",
                    values=(drive_path,), open=False, tags=("drive",)
                )
                # Add placeholder for expandability
                self.tree.insert(node, "end", text="Loading...")

        # Also add quick access shortcuts
        shortcuts_node = self.tree.insert(
            "", "end", text="  ⚡  Quick Access", values=(), open=True, tags=("drive",)
        )
        
        desktop = os.path.join(os.path.expanduser("~"), "Desktop")
        documents = os.path.join(os.path.expanduser("~"), "Documents")
        downloads = os.path.join(os.path.expanduser("~"), "Downloads")
        pictures = os.path.join(os.path.expanduser("~"), "Pictures")
        
        for name, path in [("Desktop", desktop), ("Documents", documents),
                           ("Downloads", downloads), ("Pictures", pictures)]:
            if os.path.exists(path):
                self.tree.insert(
                    shortcuts_node, "end",
                    text=f"  📁  {name}",
                    values=(path,), tags=("folder",)
                )

        # Bind tree expand event for lazy loading
        self.tree.bind("<<TreeviewOpen>>", self.on_tree_expand)

    def on_tree_expand(self, event):
        """Lazy-load subfolders when a node is expanded"""
        item_id = self.tree.focus()
        if not item_id:
            return

        # Check if already loaded (remove placeholder)
        children = self.tree.get_children(item_id)
        if children:
            first_child_text = self.tree.item(children[0], "text")
            if "Loading..." in first_child_text:
                self.tree.delete(*children)

                folder_path = self.tree.item(item_id, "values")[0] if self.tree.item(item_id, "values") else None
                if folder_path and os.path.isdir(folder_path):
                    self.load_subfolders(item_id, folder_path)

    def load_subfolders(self, parent_node, parent_path):
        """Load subdirectories of a given path into the tree, including hidden folders"""
        try:
            entries = sorted(os.listdir(parent_path))
            for entry in entries:
                full_path = os.path.join(parent_path, entry)
                if os.path.isdir(full_path):
                    is_hidden = entry.startswith(".") or is_path_hidden(full_path)
                    display_name = f"  📁  {entry}" if not is_hidden else f"  📁  {entry} (hidden)"
                    node = self.tree.insert(
                        parent_node, "end",
                        text=display_name,
                        values=(full_path,), tags=("folder",)
                    )
                    try:
                        subdirs = [d for d in os.listdir(full_path)
                                   if os.path.isdir(os.path.join(full_path, d))]
                        if subdirs:
                            self.tree.insert(node, "end", text="Loading...")
                    except PermissionError:
                        pass
        except PermissionError:
            pass

    def on_tree_select(self, event):
        """Update selected path label when tree selection changes"""
        selected = self.tree.selection()
        if selected:
            item = selected[0]
            values = self.tree.item(item, "values")
            if values:
                path = values[0]
                if os.path.isdir(path):
                    self.selected_folder = path
                    # Truncate display if too long
                    display = path if len(path) <= 45 else "..." + path[-42:]
                    self.selected_label.configure(text=display, text_color=COLORS["text_accent"])
                    self.path_entry.set(path)

    def on_tree_double_click(self, event):
        """Select the folder on double click"""
        selected = self.tree.selection()
        if selected:
            item = selected[0]
            values = self.tree.item(item, "values")
            if values:
                path = values[0]
                if os.path.isdir(path):
                    self.selected_folder = path
                    self.path_entry.set(path)
                    self.selected_label.configure(text=path, text_color=COLORS["accent_cyan"])

    def refresh_tree(self):
        """Refresh the directory tree"""
        self.populate_drives()

    def select_folder_in_tree(self, target_path):
        """Programmatically expand and select a folder in the tree."""
        if not os.path.isdir(target_path):
            return
        self.selected_folder = target_path
        self.path_entry.delete(0, ctk.END)
        self.path_entry.insert(0, target_path)
        display = target_path if len(target_path) <= 45 else "..." + target_path[-42:]
        self.selected_label.configure(text=display, text_color=COLORS["text_accent"])
        self.tree.selection_remove(*self.tree.selection())

        target_normal = os.path.normpath(target_path)
        path_parts = target_normal.split(os.sep)
        path_parts = [p for p in path_parts if p]

        self._expand_tree_path("", 0, path_parts, target_normal)

    def _expand_tree_path(self, parent_id, index, path_parts, target_normal):
        """Recursively expand tree nodes to reach and select target_path."""
        if index >= len(path_parts):
            for child in self.tree.get_children(parent_id):
                vals = self.tree.item(child, "values")
                if vals and os.path.normpath(vals[0]) == target_normal:
                    self.tree.selection_set(child)
                    self.tree.focus(child)
                    self.tree.see(child)
                    return
            self.tree.selection_set(parent_id)
            self.tree.see(parent_id)
            return

        segment = path_parts[index]
        if index == 0:
            drive_path = f"{segment}:\\"
            for child in self.tree.get_children(""):
                vals = self.tree.item(child, "values")
                if vals and os.path.normpath(vals[0]) == os.path.normpath(drive_path):
                    self.tree.item(child, open=True)
                    self.after(120, lambda c=child: self._expand_tree_path(c, 1, path_parts, target_normal))
                    return
            return

        children = self.tree.get_children(parent_id)
        if children:
            first_text = self.tree.item(children[0], "text") if children else ""
            if "Loading..." in first_text:
                self.tree.delete(*children)
                cur_path = self.tree.item(parent_id, "values")[0] if self.tree.item(parent_id, "values") else ""
                if cur_path and os.path.isdir(cur_path):
                    self.load_subfolders(parent_id, cur_path)
                self.after(200, lambda: self._expand_tree_path(parent_id, index, path_parts, target_normal))
                return

        cumulated = self._get_full_path_from_tree(parent_id)
        sub_path = os.path.join(cumulated, segment) if cumulated else segment
        for child in children:
            vals = self.tree.item(child, "values")
            if vals and os.path.normpath(vals[0]) == os.path.normpath(sub_path):
                self.tree.item(child, open=True)
                self.after(120, lambda c=child: self._expand_tree_path(c, index + 1, path_parts, target_normal))
                return

        self.tree.selection_set(parent_id)
        self.tree.see(parent_id)

    def _get_full_path_from_tree(self, item_id):
        """Walk up the tree to reconstruct the full path of a tree node."""
        path = ""
        while item_id:
            vals = self.tree.item(item_id, "values")
            if vals:
                path = vals[0]
                break
            item_id = self.tree.parent(item_id)
        return path

    # ===== Shell Integration (Windows Context Menu) =====
    def get_exe_path(self):
        if getattr(sys, 'frozen', False):
            return sys.executable
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), "Locker Pro.exe")

    def install_shell_integration(self):
        self.run_elevated("--install-shell")

    def remove_shell_integration(self):
        self.run_elevated("--remove-shell")

    def run_elevated(self, arg):
        exe = self.get_exe_path()
        if not os.path.exists(exe):
            self.show_notification("Build the .exe first with PyInstaller", "warning")
            return
        ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, arg, None, 1)

    @staticmethod
    def do_install_shell():
        import winreg
        exe_path = os.path.abspath(sys.argv[0] if not getattr(sys, 'frozen', False) else sys.executable)
        reg_paths = [
            (r"Directory\shell\LockerProLock", None, "Lock with Locker Pro"),
            (r"Directory\shell\LockerProLock", "Icon", exe_path),
            (r"Directory\shell\LockerProLock\command", None, f'"{exe_path}" --lock "%1"'),
            (r"Directory\shell\LockerProUnlock", None, "Unlock with Locker Pro"),
            (r"Directory\shell\LockerProUnlock", "Icon", exe_path),
            (r"Directory\shell\LockerProUnlock\command", None, f'"{exe_path}" --unlock "%1"'),
        ]
        for subkey, value_name, value_data in reg_paths:
            try:
                key = winreg.CreateKey(winreg.HKEY_CLASSES_ROOT, subkey)
                winreg.SetValueEx(key, value_name, 0, winreg.REG_SZ, value_data)
                winreg.CloseKey(key)
            except Exception as e:
                raise e

    @staticmethod
    def do_remove_shell():
        import winreg
        try:
            winreg.DeleteKey(winreg.HKEY_CLASSES_ROOT, r"Directory\shell\LockerProLock\command")
            winreg.DeleteKey(winreg.HKEY_CLASSES_ROOT, r"Directory\shell\LockerProLock")
            winreg.DeleteKey(winreg.HKEY_CLASSES_ROOT, r"Directory\shell\LockerProUnlock\command")
            winreg.DeleteKey(winreg.HKEY_CLASSES_ROOT, r"Directory\shell\LockerProUnlock")
        except FileNotFoundError:
            pass

    # ===== In-App Notification System =====
    def show_notification(self, message, msg_type="info", duration=4000):
        """Show an in-app notification banner. Types: success, warning, error, info"""
        if self.notification_timer:
            self.after_cancel(self.notification_timer)
            self.notification_timer = None

        theme = self.NOTIF_COLORS.get(msg_type, self.NOTIF_COLORS["info"])

        self.notification_frame.configure(
            fg_color=theme["bg"],
            border_width=2,
            border_color=theme["border"]
        )
        self.notif_icon_label.configure(text=theme["icon"], text_color=theme["border"])
        self.notif_message_label.configure(text=message)

        # Pack notification below main content, above bottom edge
        self.notification_frame.pack(fill="x", after=self.main_frame, padx=14, pady=(0, 6))

        self.notification_timer = self.after(duration, self.hide_notification)

    def hide_notification(self):
        """Hide the notification banner"""
        if self.notification_timer:
            self.after_cancel(self.notification_timer)
            self.notification_timer = None
        self.notification_frame.pack_forget()

    # ===== Logo Loading =====
    def load_application_logo(self):
        """Dynamically loads the custom icon with a theme-matching background"""
        candidates = [resource_path(os.path.join("media", "app_logo.png")),
                      resource_path(os.path.join("media", "2607132059.jpeg"))]
        logo_path = next((p for p in candidates if os.path.exists(p)), None)
        if logo_path:
            try:
                pil_img = Image.open(logo_path).convert("RGBA")
                bg_hex = COLORS["logo_bg"].lstrip("#")
                bg_r, bg_g, bg_b = int(bg_hex[0:2], 16), int(bg_hex[2:4], 16), int(bg_hex[4:6], 16)
                target_size = (70, 70)
                pil_img = pil_img.resize(target_size, Image.LANCZOS)
                bg = Image.new("RGBA", target_size, (bg_r, bg_g, bg_b, 255))
                bg.paste(pil_img, (0, 0), pil_img if pil_img.mode == "RGBA" else None)
                ctk_img = ctk.CTkImage(light_image=bg, dark_image=bg, size=target_size)
                self.logo_label.configure(image=ctk_img)
            except Exception:
                self.logo_label.configure(
                    text="🔒", font=ctk.CTkFont(size=36), text_color=COLORS["accent"]
                )
        else:
            self.logo_label.configure(
                text="🔒", font=ctk.CTkFont(size=36), text_color=COLORS["accent"]
            )

    def toggle_ui_state(self, state):
        self.lock_btn.configure(state=state)
        self.unlock_btn.configure(state=state)
        self.path_entry.configure(state=state)

    def count_total_files(self, folder_path):
        total = 0
        for root, dirs, files in os.walk(folder_path, onerror=lambda e: None):
            for file in files:
                if file not in (STATE_FILENAME, MAP_FILENAME) and file != os.path.basename(__file__):
                    total += 1
        return total

    def start_cooldown(self):
        self.cooldown_remaining = 300
        self.toggle_ui_state("disabled")
        self.update_cooldown_ui()

    def update_cooldown_ui(self):
        if self.cooldown_remaining > 0:
            mins, secs = divmod(self.cooldown_remaining, 60)
            self.status_label.configure(
                text=f"System Locked! Try again in: {mins:02d}:{secs:02d}", 
                text_color=COLORS["danger"]
            )
            self.cooldown_remaining -= 1
            self.after(1000, self.update_cooldown_ui)
        else:
            self.failed_attempts = 0
            self.status_label.configure(text="System: Ready", text_color=COLORS["text_accent"])
            self.toggle_ui_state("normal")
            self.show_notification("You can now enter your PIN again.", "success")

    def start_lock_thread(self):
        folder_path = self.path_entry.get()
        pin = self.pin_entry.get()
        if not folder_path or not pin:
            self.show_notification("Please select a valid folder and enter a PIN!", "warning")
            return
        if not os.path.isdir(folder_path):
            self.show_notification("Selected path is not a valid folder!", "warning")
            return
        if is_folder_locked(folder_path):
            self.show_notification("This folder is already locked!", "warning")
            return
        threading.Thread(target=self.bg_lock_worker, args=(folder_path, pin)).start()

    def bg_lock_worker(self, folder_path, pin):
        self.toggle_ui_state("disabled")
        write_state_file(folder_path, "lock", 0, 0)
        total_files = 0
        processed_files = 0
        skipped = 0
        try:
            for root, dirs, files in os.walk(folder_path, onerror=lambda e: None):
                for file in files:
                    full_path = os.path.join(root, file)
                    if file in (STATE_FILENAME, MAP_FILENAME) or file == os.path.basename(__file__):
                        continue
                    total_files += 1
                    try:
                        self.status_label.configure(text=f"Status: Locking {file}")
                        encrypt_file(full_path, pin)
                        processed_files += 1
                        write_state_file(folder_path, "lock", total_files, processed_files)
                        self.progress_bar.set(processed_files / total_files)
                    except (PermissionError, OSError):
                        skipped += 1
                        continue

            if total_files == 0:
                delete_state_file(folder_path)
                self.toggle_ui_state("normal")
                self.show_notification("No files found to encrypt.", "warning")
                return

            self.status_label.configure(text="Status: Encrypting names...")
            rename_items_for_lock(folder_path, pin)

            self.status_label.configure(text="Status: Hiding folder...")
            set_folder_and_subfolders_hidden(folder_path, hidden=True)

            delete_state_file(folder_path)

            msg = "Folder locked and hidden successfully!"
            if skipped > 0:
                msg += f" ({skipped} file(s) skipped due to access restrictions)"
            self.status_label.configure(text="System: Folder locked & hidden!")
            self.show_notification(msg, "success")
            write_log("LOCK", folder_path, "Success", f"{processed_files} files, {skipped} skipped")
            self.pin_entry.delete(0, ctk.END)
            self.toggle_ui_state("normal")
        except Exception as e:
            delete_state_file(folder_path)
            write_log("LOCK_FAIL", folder_path, "Error", str(e))
            self.show_notification(str(e), "error")
            self.toggle_ui_state("normal")
        self.progress_bar.set(0)

    def start_unlock_thread(self):
        folder_path = self.path_entry.get()
        pin = self.pin_entry.get()
        if not folder_path or not pin:
            self.show_notification("Please select a valid folder and enter a PIN!", "warning")
            return
        if not os.path.isdir(folder_path):
            self.show_notification("Selected path is not a valid folder!", "warning")
            return
        if not is_folder_locked(folder_path):
            self.show_notification("This folder is not locked.", "warning")
            return
        threading.Thread(target=self.bg_unlock_worker, args=(folder_path, pin)).start()

    def bg_unlock_worker(self, folder_path, pin):
        self.toggle_ui_state("disabled")

        self.status_label.configure(text="Status: Restoring names...")
        try:
            locked_files = restore_names_for_unlock(folder_path, pin)
        except Exception as e:
            write_log("UNLOCK_FAIL", folder_path, "Error", f"Failed to restore names: {e}")
            self.show_notification(f"Failed to restore file names: {e}", "error")
            self.toggle_ui_state("normal")
            return

        if locked_files:
            total_files = len(locked_files)
            locked_set = set(locked_files)
        else:
            total_files = self.count_total_files(folder_path)
            locked_set = None
        if total_files == 0:
            self.toggle_ui_state("normal")
            self.show_notification("No files found to decrypt.", "warning")
            return

        processed_files = 0
        access_failures = 0
        decrypt_failures = 0
        write_state_file(folder_path, "unlock", total_files, 0)

        for root, dirs, files in os.walk(folder_path, onerror=lambda e: None):
            for file in files:
                full_path = os.path.join(root, file)
                if file in (STATE_FILENAME, MAP_FILENAME) or file == os.path.basename(__file__): continue
                if locked_set is not None:
                    rel = os.path.relpath(full_path, folder_path)
                    if rel not in locked_set:
                        continue
                processed_files += 1
                try:
                    self.status_label.configure(text=f"Status: Unlocking {file}")
                    decrypt_file(full_path, pin)
                    write_state_file(folder_path, "unlock", total_files, processed_files)
                    self.progress_bar.set(processed_files / total_files)
                except (PermissionError, OSError):
                    access_failures += 1
                except Exception:
                    decrypt_failures += 1

        delete_state_file(folder_path)

        if decrypt_failures == 0:
            self.failed_attempts = 0
            msg = "Folder unlocked successfully!"
            if access_failures > 0:
                msg += f" ({access_failures} file(s) skipped - access denied)"
            self.status_label.configure(text="System: Folder unlocked successfully!")
            self.show_notification(msg, "success")
            write_log("UNLOCK", folder_path, "Success", f"{processed_files} files, {access_failures} access errors")
            self.pin_entry.delete(0, ctk.END)
            self.toggle_ui_state("normal")
        else:
            self.failed_attempts += 1
            self.progress_bar.set(0)
            
            if self.failed_attempts >= 3:
                write_log("COOLDOWN", folder_path, "Triggered", f"After {self.failed_attempts} failed attempts")
                self.after(0, self.start_cooldown)
            else:
                self.status_label.configure(text="System: Ready")
                self.toggle_ui_state("normal")
                remaining = 3 - self.failed_attempts
                self.show_notification(f"Incorrect PIN! {remaining} attempts left. ({decrypt_failures} decrypt errors)", "error")
                write_log("UNLOCK_FAIL", folder_path, "Wrong PIN", f"{remaining} attempts remaining, {decrypt_failures} decrypt failures")


    # ===== Update Feature =====
    def start_update_check(self, silent=True):
        if str(self.update_btn.cget("text")).startswith("Checking"):
            return
        self.update_btn.configure(state="disabled", text="Checking…")
        threading.Thread(target=self.bg_update_check, args=(silent,), daemon=True).start()

    def bg_update_check(self, silent):
        info = update_checker.check_for_update()
        self.after(0, lambda: self.finish_update_check(info, silent))

    def finish_update_check(self, info, silent):
        self.update_btn.configure(state="normal", text="🔄  Check for Updates")
        if info is None:
            if not silent:
                self.show_notification(f"You are up to date (v{update_checker.APP_VERSION}).", "success", 5000)
            return
        if silent:
            self.show_notification(f"Update v{info['version']} available!", "info", 6000)
        self.prompt_update(info)

    def prompt_update(self, info):
        if self.update_dialog and self.update_dialog.winfo_exists():
            self.update_dialog.lift()
            return
        self.update_info = info
        dlg = ctk.CTkToplevel(self.master)
        dlg.title("Update Available")
        dlg.geometry("480x460")
        dlg.resizable(False, False)
        dlg.transient(self.master)
        dlg.grab_set()
        dlg.configure(fg_color=COLORS["bg_main"])
        self.update_dialog = dlg

        ctk.CTkLabel(
            dlg, text="⬆️  Update Available",
            font=ctk.CTkFont(family="Segoe UI", size=18, weight="bold"),
            text_color=COLORS["text_primary"]
        ).pack(anchor="w", padx=20, pady=(16, 2))

        ctk.CTkLabel(
            dlg, text=f"Locker Pro  v{update_checker.APP_VERSION}  →  v{info['version']}",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=COLORS["accent_cyan"]
        ).pack(anchor="w", padx=20, pady=(0, 10))

        ctk.CTkLabel(
            dlg, text="Release notes:",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=COLORS["text_primary"]
        ).pack(anchor="w", padx=20, pady=(0, 4))

        notes = ctk.CTkTextbox(
            dlg, height=170, fg_color=COLORS["bg_panel"],
            border_color=COLORS["border"], border_width=1,
            text_color=COLORS["text_primary"],
            font=ctk.CTkFont(family="Consolas", size=10)
        )
        notes.pack(fill="x", padx=20)
        notes.insert("1.0", info["notes"])
        notes.configure(state="disabled")

        self.update_progress = ctk.CTkProgressBar(
            dlg, height=8, corner_radius=4,
            fg_color=COLORS["bg_panel"], progress_color=COLORS["accent"]
        )
        self.update_progress.pack(fill="x", padx=20, pady=(14, 4))
        self.update_progress.set(0)

        self.update_status_label = ctk.CTkLabel(
            dlg, text="",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=COLORS["text_secondary"]
        )
        self.update_status_label.pack(anchor="w", padx=20)

        btn_row = ctk.CTkFrame(dlg, fg_color="transparent")
        btn_row.pack(fill="x", padx=20, pady=(14, 16))

        self.update_install_btn = ctk.CTkButton(
            btn_row, text="⬇️  Download & Install",
            fg_color=COLORS["success"], hover_color=COLORS["success_hover"],
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            height=36, corner_radius=8, command=self.start_update_download
        )
        self.update_install_btn.pack(side="left", fill="x", expand=True, padx=(0, 6))

        ctk.CTkButton(
            btn_row, text="Later", fg_color=COLORS["bg_card_hover"],
            hover_color=COLORS["border"], text_color=COLORS["text_secondary"],
            font=ctk.CTkFont(family="Segoe UI", size=12),
            height=36, corner_radius=8, command=self.close_update_dialog
        ).pack(side="left", fill="x", expand=True, padx=(6, 0))

    def close_update_dialog(self):
        if self.update_dialog and self.update_dialog.winfo_exists():
            self.update_dialog.destroy()
        self.update_dialog = None

    def start_update_download(self):
        if not self.update_info:
            return
        self.update_install_btn.configure(state="disabled")
        self.update_status_label.configure(text="Downloading update…")
        dest = os.path.join(tempfile.gettempdir(), "Locker Pro_new.exe")
        threading.Thread(target=self.bg_update_download, args=(self.update_info, dest), daemon=True).start()

    def bg_update_download(self, info, dest):
        try:
            update_checker.download_update(info["url"], dest, self.update_progress.set)
        except Exception as e:
            self.after(0, lambda e=e: self.update_download_failed(e))
            return
        self.after(0, lambda: self.finish_update_download(dest))

    def update_download_failed(self, error):
        self.update_status_label.configure(text="Download failed.", text_color=COLORS["danger"])
        self.update_install_btn.configure(state="normal")
        self.show_notification(f"Update failed: {error}", "error")

    def finish_update_download(self, dest):
        self.update_progress.set(1)
        self.update_status_label.configure(text="Installing update…")
        if update_checker.apply_update(dest):
            self.close_update_dialog()
            self.show_notification("Update applied. Restarting…", "success", 3000)
            self.master.after(800, self.master.destroy)
        else:
            self.update_status_label.configure(text="Auto-update unavailable.", text_color=COLORS["danger"])
            self.show_notification("Run from the built .exe to auto-update.", "warning")


# --- 4. Main Application Window Controller ---
class MainApp(ctk.CTk):
    def __init__(self, startup_folder=None):
        super().__init__()
        self.title("Secure Locker Pro")
        self.geometry("820x570")
        self.resizable(False, False)
        self.configure(fg_color=COLORS["bg_main"])
        self.locker_frame = LockerFrame(self)
        self.locker_frame.pack(fill="both", expand=True)
        if startup_folder:
            self.after(300, lambda: self.locker_frame.select_folder_in_tree(startup_folder))

def _ensure_single_instance():
    """Create a named mutex; if one already exists, focus the running window and exit."""
    try:
        import ctypes
        MUTEX_NAME = "Local\\LockerPro_SingleInstance"
        handle = ctypes.windll.kernel32.CreateMutexW(None, False, MUTEX_NAME)
        if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            ctypes.windll.kernel32.CloseHandle(handle)
            hwnd = ctypes.windll.user32.FindWindowW(None, "Secure Locker Pro")
            if hwnd:
                ctypes.windll.user32.SetForegroundWindow(hwnd)
                ctypes.windll.user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            sys.exit(0)
    except Exception:
        pass


if __name__ == "__main__":
    _ensure_single_instance()
    startup_folder = None
    if len(sys.argv) >= 3:
        if sys.argv[1] in ("--lock", "--unlock"):
            path = sys.argv[2].strip("\"")
            if os.path.isdir(path):
                startup_folder = path
    elif len(sys.argv) == 2:
        arg = sys.argv[1]
        if arg == "--install-shell":
            try:
                LockerFrame.do_install_shell()
                ctk.CTk()
                import tkinter.messagebox as mb
                mb.showinfo("Locker Pro", "Shell integration installed successfully!")
            except Exception as e:
                import tkinter.messagebox as mb
                mb.showerror("Locker Pro", f"Failed to install shell integration:\n{e}")
            sys.exit(0)
        elif arg == "--remove-shell":
            try:
                LockerFrame.do_remove_shell()
                ctk.CTk()
                import tkinter.messagebox as mb
                mb.showinfo("Locker Pro", "Shell integration removed successfully!")
            except Exception as e:
                import tkinter.messagebox as mb
                mb.showerror("Locker Pro", f"Failed to remove shell integration:\n{e}")
            sys.exit(0)

    app = MainApp(startup_folder=startup_folder)
    app.mainloop()
