import ctypes
from ctypes import wintypes
import glob
import json
import os
import re
import threading
import time
import tkinter as tk

# --- Configuration ---
BRAIN_DIR = os.path.expanduser(r"~\.gemini\antigravity\brain")
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(SCRIPT_DIR, "hud_config.json")

HUD_WIDTH = 760
ALPHA_IDLE = 0.58      # Subtle subtitle transparency
ALPHA_DRAG = 0.88      # Clearer while holding Ctrl+Alt to move
MARGIN_BOTTOM = 72
POLL_INTERVAL_MS = 250
KEY_CHECK_MS = 80
STALL_WARN_SEC = 25

SPINNER_FRAMES = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]

# Antigravity-native UI palette
BG_COLOR = "#111318"
BORDER_IDLE = "#262a33"
BORDER_ACTIVE = "#3b82f6"
TEXT_PRIMARY = "#e4e7ec"
TEXT_SECONDARY = "#8b949e"
ACCENT_BLUE = "#60a5fa"
ACCENT_AMBER = "#fbbf24"
ACCENT_ORANGE = "#fb923c"
ACCENT_GREEN = "#4ade80"
ACCENT_PURPLE = "#c084fc"

# Win32 constants
GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000

MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
VK_CONTROL = 0x11
VK_MENU = 0x12  # Alt key
VK_H = 0x48
VK_Q = 0x51
WM_HOTKEY = 0x0312
HOTKEY_TOGGLE = 1
HOTKEY_QUIT = 2

WINDOWS_MCP_LABELS = {
    "Snapshot": "Inspecting screen",
    "Screenshot": "Capturing screen",
    "Click": "Clicking on screen",
    "Type": "Typing text",
    "Scroll": "Scrolling",
    "Move": "Moving cursor",
    "Shortcut": "Pressing shortcut",
    "App": "Switching app",
    "PowerShell": "Running PowerShell",
    "Wait": "Waiting",
    "WaitFor": "Waiting for UI",
    "Clipboard": "Accessing clipboard",
    "Notification": "Sending notification",
}


def enable_dpi_awareness():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def set_click_through(hwnd: int, enabled: bool):
    user32 = ctypes.windll.user32
    ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    ex_style |= WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
    if enabled:
        ex_style |= WS_EX_TRANSPARENT
    else:
        ex_style &= ~WS_EX_TRANSPARENT
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex_style)


def is_move_modifier_held() -> bool:
    user32 = ctypes.windll.user32
    ctrl = (user32.GetAsyncKeyState(VK_CONTROL) & 0x8000) != 0
    alt = (user32.GetAsyncKeyState(VK_MENU) & 0x8000) != 0
    return ctrl and alt


def unquote(val) -> str:
    s = str(val).strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        s = s[1:-1]
    return s.replace("\\\\", "\\")


def clean_text(text: str, max_chars: int = 200) -> str:
    if not text:
        return ""
    text = re.sub(r"```[\s\S]*?```", "[code]", text)
    text = re.sub(r"\*\*(.*?)\*\*", r"\1", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"^#{1,6}\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > max_chars:
        text = text[: max_chars - 1].rstrip() + "…"
    return text


def describe_tool_calls(tool_calls) -> tuple[str, str]:
    """Return (state_kind, native_antigravity_label) for the given tool_calls."""
    if not tool_calls:
        return ("IDLE", "")

    # Prioritize update_focus / update_steps if present alongside other tools
    focus_label = ""
    for tc in tool_calls:
        name = tc.get("name", "")
        args = tc.get("args", {}) if isinstance(tc.get("args"), dict) else {}
        if name == "update_focus" and "focus" in args:
            focus_label = unquote(args["focus"])
        elif name == "ask_question":
            return ("WAITING", "Waiting for your answer")

    if focus_label:
        return ("WORKING", focus_label)

    # Describe primary action in Antigravity-native wording
    labels = []
    for tc in tool_calls[:2]:
        name = tc.get("name", "tool")
        args = tc.get("args", {}) if isinstance(tc.get("args"), dict) else {}

        if name == "read_file":
            p = os.path.basename(unquote(args.get("Path", "")))
            labels.append(f"Reading {p}" if p else "Reading file")
        elif name == "edit_file":
            p = os.path.basename(unquote(args.get("Path", "")))
            labels.append(f"Editing {p}" if p else "Editing file")
        elif name == "write_file":
            p = os.path.basename(unquote(args.get("Path", "")))
            labels.append(f"Writing {p}" if p else "Writing file")
        elif name == "run_command":
            summary = unquote(args.get("toolSummary", ""))
            if summary:
                labels.append(f"Running: {summary}")
            else:
                cmd = unquote(args.get("CommandLine", ""))
                labels.append(f"Running command: {cmd[:40]}…" if len(cmd) > 40 else f"Running command: {cmd}")
        elif name == "search_web":
            q = unquote(args.get("query", ""))
            labels.append(f"Searching web: {q[:45]}" if q else "Searching the web")
        elif name == "invoke_subagent":
            role = unquote(args.get("Role", "")) or unquote(args.get("TypeName", "subagent"))
            labels.append(f"Running {role}")
        elif name == "call_mcp_tool":
            srv = unquote(args.get("ServerName", ""))
            tname = unquote(args.get("ToolName", ""))
            if srv == "windows-mcp" and tname in WINDOWS_MCP_LABELS:
                labels.append(WINDOWS_MCP_LABELS[tname])
            elif srv and tname:
                labels.append(f"Using {srv}: {tname}")
            else:
                labels.append("Using MCP tool")
        elif name in ("update_focus", "update_steps"):
            continue
        else:
            labels.append(f"Running {name}")

    if not labels:
        return ("WORKING", "Working…")
    return ("WORKING", " · ".join(labels))


class TranscriptWatcher:
    def __init__(self, brain_dir: str):
        self.brain_dir = brain_dir
        self.current_path = None
        self.offset = 0
        self.last_scan = 0.0

        # State: "IDLE", "THINKING", "WORKING", "WAITING"
        self.state = "IDLE"
        self.state_label = "Ready"
        self.state_since = time.time()
        self.latest_thinking = ""
        self.latest_message = ""

    def _find_latest_transcript(self):
        pattern = os.path.join(
            self.brain_dir, "*", ".system_generated", "logs", "transcript.jsonl"
        )
        files = glob.glob(pattern)
        if not files:
            return None
        return max(files, key=lambda p: os.path.getmtime(p))

    def poll(self) -> bool:
        now = time.time()
        changed = False

        if now - self.last_scan > 1.5 or self.current_path is None:
            self.last_scan = now
            latest = self._find_latest_transcript()
            if latest and latest != self.current_path:
                self.current_path = latest
                self.offset = 0
                self.state = "IDLE"
                self.state_label = "Ready"
                self.state_since = now
                self.latest_thinking = ""
                self.latest_message = ""
                changed = True

        if not self.current_path or not os.path.exists(self.current_path):
            return changed

        try:
            size = os.path.getsize(self.current_path)
            if size < self.offset:
                self.offset = 0
            if size > self.offset:
                with open(self.current_path, "r", encoding="utf-8", errors="replace") as f:
                    f.seek(self.offset)
                    data = f.read()
                    self.offset = f.tell()

                for line in data.splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entry = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if self._process_entry(entry, now):
                        changed = True
        except OSError:
            pass

        return changed

    def _process_entry(self, entry: dict, now: float) -> bool:
        etype = entry.get("type", "")
        updated = False

        if etype == "USER_INPUT":
            self.state = "THINKING"
            self.state_label = "Thinking…"
            self.state_since = now
            updated = True

        elif etype == "GENERIC":
            # Tool finished; Antigravity is analyzing the result
            self.state = "THINKING"
            self.state_label = "Analyzing result…"
            self.state_since = now
            updated = True

        elif etype == "PLANNER_RESPONSE":
            thinking = entry.get("thinking", "")
            if thinking:
                self.latest_thinking = clean_text(thinking, max_chars=165)
                updated = True

            tool_calls = entry.get("tool_calls")
            content = entry.get("content", "")

            if tool_calls:
                kind, label = describe_tool_calls(tool_calls)
                self.state = kind
                self.state_label = label
                self.state_since = now
                updated = True
            elif content:
                self.state = "IDLE"
                self.state_label = "Ready"
                self.state_since = now
                self.latest_message = clean_text(content, max_chars=210)
                updated = True

        return updated


class AntigravitySubtitleHUD:
    def __init__(self):
        enable_dpi_awareness()
        self.root = tk.Tk()
        self.root.title("Antigravity HUD")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", ALPHA_IDLE)
        self.root.configure(bg=BG_COLOR)

        self.visible = True
        self.move_mode = False
        self.dragging = False
        self.drag_offset_x = 0
        self.drag_offset_y = 0
        self.spinner_idx = 0
        self.custom_pos = self._load_pos()
        self.watcher = TranscriptWatcher(BRAIN_DIR)

        self._build_ui()
        self.root.update_idletasks()

        self.hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
        if not self.hwnd:
            self.hwnd = self.root.winfo_id()
        set_click_through(self.hwnd, True)

        self._reposition()
        self._bind_drag()
        self._start_hotkey_listener()
        self._check_move_key()
        self._tick()

    def _load_pos(self):
        try:
            if os.path.exists(CONFIG_PATH):
                with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if "x" in data and "y" in data:
                    return (int(data["x"]), int(data["y"]))
        except Exception:
            pass
        return None

    def _save_pos(self, x: int, y: int):
        self.custom_pos = (x, y)
        try:
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump({"x": x, "y": y}, f)
        except Exception:
            pass

    def _build_ui(self):
        self.border = tk.Frame(self.root, bg=BORDER_IDLE, padx=1, pady=1)
        self.border.pack(fill="both", expand=True)

        self.card = tk.Frame(self.border, bg=BG_COLOR, padx=18, pady=9)
        self.card.pack(fill="both", expand=True)

        # Line 1: Antigravity-native process status
        self.status_lbl = tk.Label(
            self.card,
            text="● Antigravity · Ready   (Ctrl+Alt drag | Ctrl+Shift+H hide | Q quit)",
            fg=TEXT_SECONDARY,
            bg=BG_COLOR,
            font=("Segoe UI", 9, "bold"),
            justify="center",
            anchor="center",
            wraplength=HUD_WIDTH - 40,
        )
        self.status_lbl.pack(fill="x", pady=(0, 3))

        # Line 2: Thought / reasoning summary
        self.think_lbl = tk.Label(
            self.card,
            text="",
            fg=TEXT_SECONDARY,
            bg=BG_COLOR,
            font=("Segoe UI", 9),
            justify="center",
            anchor="center",
            wraplength=HUD_WIDTH - 40,
        )
        self.think_lbl.pack(fill="x", pady=(0, 3))

        # Line 3: Latest assistant message
        self.msg_lbl = tk.Label(
            self.card,
            text="Waiting for Antigravity…",
            fg=TEXT_PRIMARY,
            bg=BG_COLOR,
            font=("Segoe UI", 11),
            justify="center",
            anchor="center",
            wraplength=HUD_WIDTH - 40,
        )
        self.msg_lbl.pack(fill="x")

    def _bind_drag(self):
        widgets = (
            self.root,
            self.border,
            self.card,
            self.status_lbl,
            self.think_lbl,
            self.msg_lbl,
        )
        for w in widgets:
            w.bind("<ButtonPress-1>", self._on_drag_start)
            w.bind("<B1-Motion>", self._on_drag_motion)
            w.bind("<ButtonRelease-1>", self._on_drag_end)

    def _on_drag_start(self, event):
        if not self.move_mode:
            return
        self.dragging = True
        self.drag_offset_x = event.x_root - self.root.winfo_x()
        self.drag_offset_y = event.y_root - self.root.winfo_y()

    def _on_drag_motion(self, event):
        if not self.dragging:
            return
        new_x = event.x_root - self.drag_offset_x
        new_y = event.y_root - self.drag_offset_y
        self.root.geometry(f"+{new_x}+{new_y}")

    def _on_drag_end(self, event):
        if self.dragging:
            self.dragging = False
            self._save_pos(self.root.winfo_x(), self.root.winfo_y())

    def _reposition(self):
        self.root.update_idletasks()
        req_h = min(max(self.root.winfo_reqheight(), 78), 260)
        if self.custom_pos is not None:
            x, y = self.custom_pos
        else:
            screen_w = self.root.winfo_screenwidth()
            screen_h = self.root.winfo_screenheight()
            x = (screen_w - HUD_WIDTH) // 2
            y = screen_h - req_h - MARGIN_BOTTOM
        self.root.geometry(f"{HUD_WIDTH}x{req_h}+{x}+{y}")

    def _check_move_key(self):
        held = is_move_modifier_held()
        if held and not self.move_mode:
            self.move_mode = True
            set_click_through(self.hwnd, False)
            self.root.attributes("-alpha", ALPHA_DRAG)
            self.border.config(bg=BORDER_ACTIVE)
            self.card.config(cursor="fleur")
            self.status_lbl.config(
                text="✋ Move Mode — Drag to reposition HUD", fg=ACCENT_BLUE
            )
        elif not held and self.move_mode and not self.dragging:
            self.move_mode = False
            set_click_through(self.hwnd, True)
            self.root.attributes("-alpha", ALPHA_IDLE)
            self.border.config(bg=BORDER_IDLE)
            self.card.config(cursor="")
            self._update_status_line()

        self.root.after(KEY_CHECK_MS, self._check_move_key)

    def _update_status_line(self):
        if self.move_mode:
            return

        state = self.watcher.state
        label = self.watcher.state_label
        elapsed = int(time.time() - self.watcher.state_since)
        spin = SPINNER_FRAMES[self.spinner_idx % len(SPINNER_FRAMES)]
        self.spinner_idx += 1

        if state == "THINKING":
            color = ACCENT_ORANGE if elapsed >= STALL_WARN_SEC else ACCENT_BLUE
            self.status_lbl.config(
                text=f"{spin} Antigravity · {label} ({elapsed}s)", fg=color
            )
        elif state == "WORKING":
            color = ACCENT_ORANGE if elapsed >= STALL_WARN_SEC else ACCENT_AMBER
            self.status_lbl.config(
                text=f"{spin} Antigravity · {label} ({elapsed}s)", fg=color
            )
        elif state == "WAITING":
            self.status_lbl.config(
                text=f"◈ Antigravity · {label}", fg=ACCENT_PURPLE
            )
        else:
            self.status_lbl.config(
                text="● Antigravity · Ready   (Ctrl+Alt drag | Ctrl+Shift+H hide)",
                fg=ACCENT_GREEN,
            )

    def _tick(self):
        changed = self.watcher.poll()
        self._update_status_line()

        if changed:
            if self.watcher.latest_thinking:
                self.think_lbl.config(text=f"Thought · {self.watcher.latest_thinking}")
            if self.watcher.latest_message:
                self.msg_lbl.config(text=self.watcher.latest_message)
            if not self.dragging:
                self._reposition()

        self.root.after(POLL_INTERVAL_MS, self._tick)

    def _toggle_visibility(self):
        if self.visible:
            self.root.withdraw()
            self.visible = False
        else:
            self.root.deiconify()
            self._reposition()
            self.visible = True

    def _quit(self):
        self.root.destroy()

    def _start_hotkey_listener(self):
        def listen():
            user32 = ctypes.windll.user32
            user32.RegisterHotKey(None, HOTKEY_TOGGLE, MOD_CONTROL | MOD_SHIFT, VK_H)
            user32.RegisterHotKey(None, HOTKEY_QUIT, MOD_CONTROL | MOD_SHIFT, VK_Q)
            msg = wintypes.MSG()
            try:
                while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
                    if msg.message == WM_HOTKEY:
                        if msg.wParam == HOTKEY_TOGGLE:
                            self.root.after(0, self._toggle_visibility)
                        elif msg.wParam == HOTKEY_QUIT:
                            self.root.after(0, self._quit)
                            break
            finally:
                user32.UnregisterHotKey(None, HOTKEY_TOGGLE)
                user32.UnregisterHotKey(None, HOTKEY_QUIT)

        t = threading.Thread(target=listen, daemon=True)
        t.start()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    app = AntigravitySubtitleHUD()
    app.run()
