"""
tracker.py — Background interaction collector.
Captures mouse, keyboard, scroll, idle, and active window every 5 seconds.
Saves snapshots to encrypted SQLite.

Usage:
    python tracker.py --session my_session --duration 300
    python tracker.py --session my_session  (runs until Ctrl+C)
"""

import time
import threading
import argparse
import uuid
import platform
from datetime import datetime
from collections import defaultdict

# Conditional import for window tracking per OS
system = platform.system()

try:
    from pynput import mouse as pynput_mouse
    from pynput import keyboard as pynput_keyboard
    PYNPUT_AVAILABLE = True
except ImportError:
    PYNPUT_AVAILABLE = False
    print("[WARN] pynput not installed. Run: pip install pynput")

try:
    import psutil
    PSUTIL_AVAILABLE = True
except ImportError:
    PSUTIL_AVAILABLE = False

import database as db

# ─── Globals for counting between snapshots ───────────────────────────────────
_lock = threading.Lock()
_state = {
    "mouse_moves": 0,
    "keystrokes": 0,
    "scroll_events": 0,
    "last_input_time": time.time(),
}

SNAPSHOT_INTERVAL = 5   # seconds between each raw capture
WINDOW_SIZE = 30        # seconds per analysis window (30 as required)


# ─── Input Listeners ──────────────────────────────────────────────────────────

def _on_move(x, y):
    with _lock:
        _state["mouse_moves"] += 1
        _state["last_input_time"] = time.time()


def _on_scroll(x, y, dx, dy):
    with _lock:
        _state["scroll_events"] += 1
        _state["last_input_time"] = time.time()


def _on_press(key):
    with _lock:
        _state["keystrokes"] += 1
        _state["last_input_time"] = time.time()


def start_listeners():
    if not PYNPUT_AVAILABLE:
        print("[WARN] Listeners not started — pynput unavailable.")
        return None, None

    m_listener = pynput_mouse.Listener(on_move=_on_move, on_scroll=_on_scroll)
    k_listener = pynput_keyboard.Listener(on_press=_on_press)
    m_listener.daemon = True
    k_listener.daemon = True
    m_listener.start()
    k_listener.start()
    return m_listener, k_listener


# ─── Active Window Detection ──────────────────────────────────────────────────

def get_active_window() -> str:
    """Get current focused application name, cross-platform."""
    try:
        if system == "Windows":
            import ctypes
            hwnd = ctypes.windll.user32.GetForegroundWindow()
            length = ctypes.windll.user32.GetWindowTextLengthW(hwnd) + 1
            buf = ctypes.create_unicode_buffer(length)
            ctypes.windll.user32.GetWindowTextW(hwnd, buf, length)
            return buf.value or "Unknown"

        elif system == "Darwin":  # macOS
            from AppKit import NSWorkspace
            app = NSWorkspace.sharedWorkspace().activeApplication()
            return app.get("NSApplicationName", "Unknown")

        elif system == "Linux":
            import subprocess
            result = subprocess.run(
                ["xdotool", "getactivewindow", "getwindowname"],
                capture_output=True, text=True, timeout=1
            )
            return result.stdout.strip() or "Unknown"

    except Exception:
        pass

    # Fallback: use psutil to get process with most CPU
    if PSUTIL_AVAILABLE:
        try:
            procs = [(p.cpu_percent(0.1), p.name())
                     for p in psutil.process_iter(['name', 'cpu_percent'])]
            procs.sort(reverse=True)
            return procs[0][1] if procs else "Unknown"
        except Exception:
            pass

    return "Unknown"


def get_idle_time() -> float:
    """Seconds since last user input."""
    return time.time() - _state["last_input_time"]


def get_cpu() -> float:
    if PSUTIL_AVAILABLE:
        return psutil.cpu_percent(interval=None)
    return 0.0


# ─── Snapshot Capture ─────────────────────────────────────────────────────────

def capture_and_reset(session_id: str) -> dict:
    """Read current counters, reset them, save to DB."""
    with _lock:
        snapshot = {
            "ts": datetime.now().isoformat(),
            "window_name": get_active_window(),
            "mouse_moves": _state["mouse_moves"],
            "keystrokes": _state["keystrokes"],
            "scroll_events": _state["scroll_events"],
            "idle_seconds": get_idle_time(),
            "cpu_percent": get_cpu(),
            "session_id": session_id,
        }
        _state["mouse_moves"] = 0
        _state["keystrokes"] = 0
        _state["scroll_events"] = 0

    db.insert_snapshot(
        snapshot["ts"],
        snapshot["window_name"],
        snapshot["mouse_moves"],
        snapshot["keystrokes"],
        snapshot["scroll_events"],
        snapshot["idle_seconds"],
        snapshot["cpu_percent"],
        session_id
    )

    return snapshot


# ─── Main Tracker Loop ────────────────────────────────────────────────────────

def run(session_id: str = None, duration: int = None, password: str = "attention_mapper_default"):
    """
    Main entry point.
    Args:
        session_id: unique name for this tracking session
        duration:   how many seconds to run (None = until Ctrl+C)
        password:   encryption key password
    """
    db.init_cipher(password)
    db.init_db()

    if not session_id:
        session_id = f"session_{uuid.uuid4().hex[:8]}"

    started_at = datetime.now().isoformat()
    db.create_session(session_id, started_at)

    print(f"\n{'='*50}")
    print(f"  Attention Mapper — Session: {session_id}")
    print(f"  Snapshot interval: {SNAPSHOT_INTERVAL}s")
    print(f"  Analysis window:   {WINDOW_SIZE}s")
    print(f"  Duration:          {duration or 'until Ctrl+C'}s")
    print(f"  Encryption:        AES-256 (Fernet/PBKDF2)")
    print(f"{'='*50}\n")

    start_listeners()

    start_time = time.time()
    snapshot_count = 0

    try:
        while True:
            time.sleep(SNAPSHOT_INTERVAL)
            snap = capture_and_reset(session_id)
            snapshot_count += 1
            print(f"  [{snap['ts'][11:19]}] App: {snap['window_name'][:30]:<30} "
                  f"| Keys: {snap['keystrokes']:3d} "
                  f"| Mouse: {snap['mouse_moves']:4d} "
                  f"| Idle: {snap['idle_seconds']:.1f}s")

            if duration and (time.time() - start_time) >= duration:
                print(f"\n[TRACKER] Duration reached. Stopping.")
                break

    except KeyboardInterrupt:
        print(f"\n[TRACKER] Interrupted by user.")

    db.close_session(
        session_id,
        datetime.now().isoformat(),
        snapshot_count,
        snapshot_count  # approximate
    )
    print(f"\n[TRACKER] Session '{session_id}' saved. {snapshot_count} snapshots collected.")
    return session_id


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Attention Tracker")
    parser.add_argument("--session", type=str, default=None, help="Session name")
    parser.add_argument("--duration", type=int, default=None, help="Duration in seconds")
    parser.add_argument("--password", type=str, default="attention_mapper_default", help="Encryption password")
    args = parser.parse_args()

    run(session_id=args.session, duration=args.duration, password=args.password)
