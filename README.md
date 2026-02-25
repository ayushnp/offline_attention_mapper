# 🧠 Attention Mapper — Hackathon Edition

> Offline · Encrypted · K-Means Clustering · No Surveillance

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        ATTENTION MAPPER                         │
├────────────────────┬────────────────────┬───────────────────────┤
│   DATA COLLECTION  │     ANALYSIS        │     VISUALIZATION     │
│                    │                     │                       │
│  tracker.py        │   analyzer.py       │   dashboard/          │
│  ┌──────────────┐  │  ┌───────────────┐  │  ┌─────────────────┐  │
│  │ pynput       │  │  │ pandas        │  │  │ index.html      │  │
│  │ Mouse events │  │  │ Feature eng.  │  │  │ Chart.js        │  │
│  │ Key events   │──┼─▶│ 30s windows   │  │  │ Timeline strip  │  │
│  │ Scroll       │  │  │               │──┼─▶│ Donut chart     │  │
│  │ Idle detect  │  │  │ sklearn       │  │  │ Bar chart       │  │
│  │ Window name  │  │  │ KMeans(k=4)   │  │  │ App table       │  │
│  └──────┬───────┘  │  │ Silhouette    │  │  └─────────────────┘  │
│         │          │  │ scoring       │  │                       │
│         ▼          │  └──────┬────────┘  │                       │
│  ┌──────────────┐  │         │           │                       │
│  │ database.py  │  │         ▼           │                       │
│  │ SQLite       │  │  ┌───────────────┐  │                       │
│  │ AES-256 enc  │◀─┼──│ Labels:       │  │                       │
│  │ PBKDF2 key   │  │  │ Deep Work     │  │                       │
│  │ Per-field    │  │  │ Browsing      │  │                       │
│  │ encryption   │  │  │ Passive Focus │  │                       │
│  └──────────────┘  │  │ Disengaged    │  │                       │
│                    │  └───────────────┘  │                       │
└────────────────────┴────────────────────┴───────────────────────┘
```

## K-Means Feature Vectors

Each **30-second window** becomes a 4D feature vector:

```
[mouse_moves_total, keystrokes_total, scroll_events_total, avg_idle_seconds]
     ↓                   ↓                   ↓                   ↓
  navigation          typing              reading              distraction
```

Normalized with `StandardScaler` → K-Means → Silhouette score selects best K

## Attention State Labels

| State | Color | Score | Signals |
|---|---|---|---|
| 🟢 Deep Work | `#00d4aa` | 100 | High keystrokes, low idle |
| 🔵 Active Browsing | `#4d9fff` | 65 | High mouse + scroll |
| 🟡 Passive Focus | `#ffd166` | 40 | Low all, low idle |
| 🔴 Disengaged | `#ff6b6b` | 10 | High idle, all signals low |

## Database Schema

```sql
-- snapshots: raw 5-second captures
snapshots(id, ts, window_name_enc*, mouse_moves, keystrokes,
          scroll_events, idle_seconds, cpu_percent, session_id)

-- clusters: analyzed 30-second windows
clusters(id, window_start, window_end, cluster_id, cluster_label,
         app_name_enc*, mouse_sum, key_sum, scroll_sum, avg_idle, session_id)

-- app_attention: per-app stats
app_attention(id, session_id, app_name_enc*, total_seconds,
              deep_work_s, browsing_s, passive_s, disengaged_s, avg_score)

-- sessions: session metadata
sessions(session_id, started_at, ended_at, total_snapshots)

-- * = AES-256 encrypted field
```

## Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Run full pipeline (30 second demo)
python main.py --duration 30

# 3. Or generate sample data instantly (no tracking needed)
python generate_sample.py

# 4. Open dashboard
# Open dashboard/index.html in browser → click Load JSON → select data/*_results.json

# Other commands:
python main.py --duration 300 --session work_morning   # 5 minute session
python main.py --analyze-only --session work_morning   # re-analyze existing
python main.py --list-sessions                          # show all sessions
```

## Files

```
attention-mapper/
├── main.py                  # single entry point
├── tracker.py               # interaction data collector (pynput)
├── analyzer.py              # K-Means clustering engine
├── database.py              # encrypted SQLite layer
├── generate_sample.py       # demo data generator
├── requirements.txt
├── data/
│   ├── attention.db         # encrypted SQLite database
│   ├── .keyfile             # encryption key (gitignore this!)
│   ├── .salt                # PBKDF2 salt (gitignore this!)
│   └── *_results.json       # dashboard-ready output
└── dashboard/
    └── index.html           # offline HTML dashboard
```

## Privacy

- App/window names are **AES-256 encrypted** in SQLite using Fernet
- Key derived from password using **PBKDF2 with 480,000 iterations**
- No internet connection required at any point
- No keystroke content is recorded — only counts
- No screenshots, no biometrics, no surveillance
