# Antigravity HUD (`agy-hud`)

A lightweight, translucent, click-through **subtitle-style floating HUD** for **Google Antigravity** on Windows.  
When Antigravity controls your desktop and covers its own chat window, `agy-hud` stays on top and streams live agent status, thoughts, and replies in real time without blocking mouse clicks.

## Features

- **Zero external dependencies** — built with Python standard library (`tkinter` + Win32 `ctypes`).
- **Always-on-Top & Click-Through** — never interferes with mouse clicks or AI desktop automation.
- **Antigravity-Native Status & Wording** — automatically tails the latest Antigravity `transcript.jsonl` and displays:
  - `Thinking…` / `Analyzing result…` with live spinner & elapsed timer
  - Live `update_focus` & tool-specific labels (`Reading`, `Editing`, `Running`, `Inspecting screen`, `Clicking on screen`, etc.)
  - `Waiting for your answer` & `Ready` states
  - Automatic stall warning color if a step runs longer than 25 seconds
- **Drag to Reposition** — hold **`Ctrl + Alt`** to temporarily unlock the HUD and drag it anywhere on screen (position is saved automatically).

## Usage

1. Make sure Python 3.10+ is installed on Windows.
2. Double-click **`start_hud.vbs`** to launch silently in the background (or run `python agy_hud.py`).
3. To stop, press **`Ctrl + Shift + Q`** or run **`stop_hud.bat`**.

## Hotkeys

| Shortcut | Action |
|---|---|
| **`Ctrl + Alt`** (hold + drag) | Unlock and move HUD position |
| **`Ctrl + Shift + H`** | Show / Hide HUD |
| **`Ctrl + Shift + Q`** | Quit HUD |
