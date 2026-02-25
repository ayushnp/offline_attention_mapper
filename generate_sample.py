"""
generate_sample.py — Generate synthetic session data to test the dashboard.
Simulates 30 minutes of realistic work patterns.

Usage:
    python generate_sample.py
    → Creates: data/demo_session_results.json
"""

import json
import random
import numpy as np
from datetime import datetime, timedelta
from pathlib import Path

random.seed(42)
np.random.seed(42)

APPS = [
    "VS Code", "Chrome", "Terminal", "Slack", "Notion",
    "YouTube", "Spotify", "Finder", "PyCharm", "Firefox"
]

STATES = {
    "Deep Work":       {"color": "#00d4aa", "score": 1.0},
    "Active Browsing": {"color": "#4d9fff", "score": 0.65},
    "Passive Focus":   {"color": "#ffd166", "score": 0.4},
    "Disengaged":      {"color": "#ff6b6b", "score": 0.1},
}

# Work pattern: deep work → browsing → passive → disengaged cycles
def make_pattern(n_windows=60):
    pattern = []
    state_sequence = [
        ("Deep Work", 8), ("Active Browsing", 5), ("Deep Work", 10),
        ("Passive Focus", 4), ("Disengaged", 3), ("Active Browsing", 6),
        ("Deep Work", 12), ("Passive Focus", 5), ("Disengaged", 4),
        ("Active Browsing", 3),
    ]
    for state, count in state_sequence:
        pattern.extend([state] * count)
    pattern = pattern[:n_windows]
    while len(pattern) < n_windows:
        pattern.append("Passive Focus")
    return pattern

def generate():
    session_id = "demo_session"
    n_windows = 60  # 60 × 30s = 30 minutes
    start_time = datetime.now().replace(hour=9, minute=0, second=0, microsecond=0)
    pattern = make_pattern(n_windows)

    # App assignment per state
    state_apps = {
        "Deep Work": ["VS Code", "PyCharm", "Terminal"],
        "Active Browsing": ["Chrome", "Firefox", "Slack"],
        "Passive Focus": ["Notion", "Chrome", "YouTube"],
        "Disengaged": ["Spotify", "Finder", "YouTube"],
    }

    timeline = []
    for i, state in enumerate(pattern):
        ws = start_time + timedelta(seconds=i * 30)
        we = ws + timedelta(seconds=30)
        app = random.choice(state_apps[state])
        score = STATES[state]["score"] + random.uniform(-0.05, 0.05)
        score = max(0.05, min(1.0, score))

        timeline.append({
            "window_start": ws.isoformat(),
            "window_end": we.isoformat(),
            "cluster_id": list(STATES.keys()).index(state),
            "cluster_label": state,
            "color": STATES[state]["color"],
            "app": app,
            "mouse": random.randint(10, 800) if state != "Disengaged" else random.randint(0, 20),
            "keys": random.randint(50, 400) if state == "Deep Work" else random.randint(0, 80),
            "scroll": random.randint(5, 60) if state == "Active Browsing" else random.randint(0, 15),
            "idle": random.uniform(20, 29) if state == "Disengaged" else random.uniform(0, 8),
            "attention_score": round(score, 3),
        })

    # Distribution
    from collections import Counter
    counts = Counter(pattern)
    total = len(pattern)
    distribution = {
        state: {
            "count": counts[state],
            "percent": round(counts[state] / total * 100, 1),
            "minutes": round(counts[state] * 0.5, 1),
            "color": STATES[state]["color"],
        }
        for state in STATES if counts[state] > 0
    }

    # App summary
    from collections import defaultdict
    app_time = defaultdict(lambda: {s: 0 for s in STATES})
    for w in timeline:
        app_time[w["app"]][w["cluster_label"]] += 30

    app_summary = []
    for app, times in sorted(app_time.items(), key=lambda x: -sum(x[1].values())):
        total_s = sum(times.values())
        deep = times["Deep Work"]
        browse = times["Active Browsing"]
        passive = times["Passive Focus"]
        dis = times["Disengaged"]
        score = (deep*1.0 + browse*0.65 + passive*0.4 + dis*0.1) / max(total_s, 1)

        app_summary.append({
            "app": app,
            "total_minutes": round(total_s / 60, 1),
            "deep_work_pct": round(deep / max(total_s, 1) * 100, 1),
            "browsing_pct": round(browse / max(total_s, 1) * 100, 1),
            "passive_pct": round(passive / max(total_s, 1) * 100, 1),
            "disengaged_pct": round(dis / max(total_s, 1) * 100, 1),
            "avg_score": round(score, 3),
            "score_pct": round(score * 100, 1),
        })

    overall = round(sum(w["attention_score"] for w in timeline) / len(timeline) * 100, 1)

    output = {
        "session_id": session_id,
        "generated_at": datetime.now().isoformat(),
        "total_windows": n_windows,
        "total_minutes": round(n_windows * 0.5, 1),
        "overall_attention_score": overall,
        "timeline": timeline,
        "distribution": distribution,
        "app_summary": app_summary,
        "colors": {s: STATES[s]["color"] for s in STATES},
    }

    from pathlib import Path
    data_dir = Path(__file__).parent / "data"
    data_dir.mkdir(exist_ok=True)
    out = str(data_dir / "demo_session_results.json")
    with open(out, "w") as f:
        json.dump(output, f, indent=2)

    print(f"[DEMO] Generated {n_windows} windows × 30s = {n_windows*0.5:.0f} minutes")
    print(f"[DEMO] Saved to: {out}")
    print(f"[DEMO] Overall attention score: {overall}/100")
    print(f"\n[DEMO] Load dashboard/index.html and click 'Load JSON' → select {out}")


if __name__ == "__main__":
    generate()