"""
main.py — Single entry point for the Attention Mapper system.

Usage examples:
    python main.py                          # Track + Analyze (30s demo)
    python main.py --duration 300           # Track 5 minutes
    python main.py --session work_morning   # Named session
    python main.py --analyze-only --session work_morning   # Re-analyze existing session
    python main.py --list-sessions          # Show all saved sessions
    python main.py --serve                  # Just open the dashboard
"""

import argparse
import os
import subprocess
import sys
import uuid
import webbrowser
from pathlib import Path
from datetime import datetime

import database as db
import tracker
import analyzer


def print_banner():
    print("""
╔═══════════════════════════════════════════════════════╗
║          ATTENTION MAPPER  v1.0                       ║
║  Offline · Encrypted · K-Means Clustering             ║
╚═══════════════════════════════════════════════════════╝
    """)


def list_sessions():
    db.init_db()
    sessions = db.fetch_all_sessions()
    if not sessions:
        print("No sessions found.")
        return
    print(f"\n{'SESSION ID':<30} {'STARTED':<25} {'ENDED':<25} {'SNAPSHOTS'}")
    print("─" * 90)
    for s in sessions:
        ended = s['ended_at'][:19] if s['ended_at'] else '(running)'
        print(f"{s['session_id']:<30} {s['started_at'][:19]:<25} {ended:<25} {s['total_snapshots']}")


def open_dashboard(session_id: str = None):
    """Start a local HTTP server and open the dashboard."""
    import http.server
    import threading

    dashboard_dir = Path("dashboard")
    os.chdir(dashboard_dir)

    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, format, *args): pass  # suppress logs

    port = 8765
    server = http.server.HTTPServer(('localhost', port), Handler)
    thread = threading.Thread(target=server.serve_forever)
    thread.daemon = True
    thread.start()

    url = f"http://localhost:{port}"
    print(f"\n[DASHBOARD] Serving at {url}")
    print(f"[DASHBOARD] Load your session JSON from: data/{session_id}_results.json" if session_id else "")
    print(f"[DASHBOARD] Press Ctrl+C to stop.\n")

    webbrowser.open(url)

    try:
        while True:
            import time; time.sleep(1)
    except KeyboardInterrupt:
        print("\n[DASHBOARD] Shutting down.")


def run_full_pipeline(session_id: str, duration: int, password: str, k: int = None):
    """Track → Analyze → Save JSON → Open dashboard."""
    print_banner()

    print(f"[PIPELINE] Session: {session_id}")
    print(f"[PIPELINE] Duration: {duration}s")
    print(f"[PIPELINE] Encryption: PBKDF2/Fernet AES-256\n")

    if duration < 60:
        print(f"  ⚠  WARNING: {duration}s may produce very few windows.")
        print(f"     K-Means works best with 60s+ (= 2+ windows).")
        print(f"     For a real session use: --duration 300\n")

    # Step 1: Track
    print("─" * 50)
    print("  STEP 1/3 — Collecting Interaction Data")
    print("─" * 50)
    tracker.run(session_id=session_id, duration=duration, password=password)

    # Step 2: Analyze
    print("\n" + "─" * 50)
    print("  STEP 2/3 — Running K-Means Analysis")
    print("─" * 50)
    result = analyzer.analyze(session_id=session_id, k=k, password=password)

    # Step 3: Open dashboard
    print("\n" + "─" * 50)
    print("  STEP 3/3 — Opening Dashboard")
    print("─" * 50)
    print(f"\n  Load file:  data/{session_id}_results.json")
    open_dashboard(session_id)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Attention Mapper — Offline K-Means attention tracking"
    )
    parser.add_argument("--session", type=str, default=None,
                        help="Session name (auto-generated if omitted)")
    parser.add_argument("--duration", type=int, default=30,
                        help="Tracking duration in seconds (default: 30)")
    parser.add_argument("--password", type=str, default="attention_mapper_default",
                        help="Encryption password for SQLite data")
    parser.add_argument("--k", type=int, default=None,
                        help="Force K clusters (auto-detect if omitted)")
    parser.add_argument("--analyze-only", action="store_true",
                        help="Skip tracking, analyze existing session")
    parser.add_argument("--list-sessions", action="store_true",
                        help="List all saved sessions")
    parser.add_argument("--serve", action="store_true",
                        help="Just open the dashboard server")

    args = parser.parse_args()

    if args.list_sessions:
        list_sessions()
        sys.exit(0)

    if args.serve:
        open_dashboard()
        sys.exit(0)

    session_id = args.session or f"session_{uuid.uuid4().hex[:8]}"

    if args.analyze_only:
        db.init_cipher(args.password)
        result = analyzer.analyze(session_id=session_id, k=args.k, password=args.password)
        print(f"\nDone. Open dashboard/index.html and load: data/{session_id}_results.json")
    else:
        run_full_pipeline(
            session_id=session_id,
            duration=args.duration,
            password=args.password,
            k=args.k
        )