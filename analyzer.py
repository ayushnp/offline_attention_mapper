"""
analyzer.py — K-Means clustering engine.
Groups 30-second interaction windows into attention states.
Also computes per-application attention metrics.

Usage:
    python analyzer.py --session my_session
    python analyzer.py --session my_session --k 4
"""

import argparse
import json
import numpy as np
import pandas as pd
from datetime import datetime, timedelta
from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import silhouette_score
from collections import defaultdict

import database as db

# ─── Cluster Label Assignment ─────────────────────────────────────────────────

ATTENTION_LABELS = {
    "deep_work":    "Deep Work",
    "browsing":     "Active Browsing",
    "passive":      "Passive Focus",
    "disengaged":   "Disengaged",
}

ATTENTION_COLORS = {
    "Deep Work":        "#00d4aa",
    "Active Browsing":  "#4d9fff",
    "Passive Focus":    "#ffd166",
    "Disengaged":       "#ff6b6b",
}

ATTENTION_SCORES = {
    "Deep Work": 1.0,
    "Active Browsing": 0.65,
    "Passive Focus": 0.4,
    "Disengaged": 0.1,
}


def label_cluster(centroid: np.ndarray, feature_names: list[str]) -> str:
    """
    Heuristically label a cluster centroid.
    Features (normalized): mouse_sum, key_sum, scroll_sum, avg_idle
    """
    d = dict(zip(feature_names, centroid))
    mouse = d.get("mouse_sum", 0)
    keys = d.get("key_sum", 0)
    idle = d.get("avg_idle", 0)
    scroll = d.get("scroll_sum", 0)

    # High keyboard → Deep Work
    if keys > 0.5:
        return "Deep Work"
    # High mouse + scroll → Browsing
    if mouse > 0.3 or scroll > 0.3:
        return "Active Browsing"
    # Low activity but not idle → Passive Focus
    if idle < 0.5:
        return "Passive Focus"
    # Everything low, high idle → Disengaged
    return "Disengaged"


# ─── Feature Engineering ──────────────────────────────────────────────────────

def build_windows(snapshots: list[dict], window_seconds: int = 30) -> pd.DataFrame:
    """
    Aggregate raw snapshots into fixed-size windows.
    Returns DataFrame with one row per window.
    """
    if not snapshots:
        raise ValueError("No snapshots to analyze.")

    df = pd.DataFrame(snapshots)
    df["ts"] = pd.to_datetime(df["ts"])
    df = df.sort_values("ts").reset_index(drop=True)

    windows = []
    start = df["ts"].iloc[0]
    end_time = df["ts"].iloc[-1]

    while start < end_time:
        end = start + timedelta(seconds=window_seconds)
        mask = (df["ts"] >= start) & (df["ts"] < end)
        chunk = df[mask]

        if chunk.empty:
            start = end
            continue

        # Dominant app in this window
        app_counts = chunk["window_name"].value_counts()
        dominant_app = app_counts.index[0] if not app_counts.empty else "Unknown"

        windows.append({
            "window_start": start.isoformat(),
            "window_end": end.isoformat(),
            "mouse_sum": int(chunk["mouse_moves"].sum()),
            "key_sum": int(chunk["keystrokes"].sum()),
            "scroll_sum": int(chunk["scroll_events"].sum()),
            "avg_idle": float(chunk["idle_seconds"].mean()),
            "avg_cpu": float(chunk["cpu_percent"].mean()),
            "dominant_app": dominant_app,
        })

        start = end

    return pd.DataFrame(windows)


# ─── K-Means Clustering ───────────────────────────────────────────────────────

FEATURE_COLS = ["mouse_sum", "key_sum", "scroll_sum", "avg_idle"]


def find_best_k(X_scaled: np.ndarray, k_range: range = range(2, 7)) -> int:
    """Find optimal K using silhouette score."""
    if len(X_scaled) < 4:
        return 2

    best_k, best_score = 2, -1
    for k in k_range:
        if k >= len(X_scaled):
            break
        km = KMeans(n_clusters=k, random_state=42, n_init=10)
        labels = km.fit_predict(X_scaled)
        try:
            score = silhouette_score(X_scaled, labels)
            print(f"  K={k}  silhouette={score:.4f}")
            if score > best_score:
                best_score, best_k = score, k
        except Exception:
            pass

    print(f"  → Best K = {best_k} (score={best_score:.4f})")
    return best_k


def run_kmeans(windows_df: pd.DataFrame, k: int = None) -> tuple[pd.DataFrame, KMeans, StandardScaler]:
    """Run K-Means on windows, return labeled DataFrame."""
    X = windows_df[FEATURE_COLS].values
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)

    n_samples = len(X_scaled)

    # ── Too few samples: label directly without K-Means ──────────────────────
    if n_samples < 2:
        print(f"\n[ANALYZE] Only {n_samples} window — labeling directly (need more data for K-Means).")
        windows_df = windows_df.copy()
        windows_df["cluster_id"] = 0
        row = windows_df.iloc[0]
        direct_label = label_cluster(
            [row["mouse_sum"], row["key_sum"], row["scroll_sum"], row["avg_idle"]],
            FEATURE_COLS
        )
        windows_df["cluster_label"] = direct_label
        windows_df["attention_score"] = ATTENTION_SCORES.get(direct_label, 0.3)
        print(f"  Labeled as: {direct_label}")
        # Dummy model so callers don't break
        km = KMeans(n_clusters=1, random_state=42, n_init=1)
        km.fit(X_scaled)
        return windows_df, km, scaler

    # ── Auto-select K, capped at n_samples ───────────────────────────────────
    if k is None:
        print("\n[ANALYZE] Finding optimal K...")
        k = find_best_k(X_scaled)

    k = min(k, n_samples)  # never ask for more clusters than samples
    print(f"\n[ANALYZE] Running K-Means with K={k} on {n_samples} windows...")
    km = KMeans(n_clusters=k, random_state=42, n_init=10)
    windows_df = windows_df.copy()
    windows_df["cluster_id"] = km.fit_predict(X_scaled)

    # Label each cluster based on its centroid (in original scale)
    centroids_original = scaler.inverse_transform(km.cluster_centers_)
    cluster_labels = {}
    for i, centroid in enumerate(centroids_original):
        label = label_cluster(centroid, FEATURE_COLS)
        cluster_labels[i] = label
        print(f"  Cluster {i}: {label}  (centroid={dict(zip(FEATURE_COLS, centroid.round(1)))})")

    windows_df["cluster_label"] = windows_df["cluster_id"].map(cluster_labels)
    windows_df["attention_score"] = windows_df["cluster_label"].map(ATTENTION_SCORES).fillna(0.3)

    return windows_df, km, scaler


# ─── Per-App Attention Stats ──────────────────────────────────────────────────

def compute_app_stats(windows_df: pd.DataFrame, window_seconds: int = 30) -> dict[str, dict]:
    """
    For each app, compute how much time was spent in each attention state.
    Returns dict keyed by app name.
    """
    app_stats = defaultdict(lambda: {
        "total": 0.0,
        "deep_work": 0.0,
        "browsing": 0.0,
        "passive": 0.0,
        "disengaged": 0.0,
        "scores": [],
    })

    for _, row in windows_df.iterrows():
        app = row["dominant_app"]
        label = row["cluster_label"]
        score = row["attention_score"]

        app_stats[app]["total"] += window_seconds
        app_stats[app]["scores"].append(score)

        if label == "Deep Work":
            app_stats[app]["deep_work"] += window_seconds
        elif label == "Active Browsing":
            app_stats[app]["browsing"] += window_seconds
        elif label == "Passive Focus":
            app_stats[app]["passive"] += window_seconds
        else:
            app_stats[app]["disengaged"] += window_seconds

    # Compute avg attention score per app
    result = {}
    for app, stats in app_stats.items():
        scores = stats.pop("scores")
        stats["avg_score"] = float(np.mean(scores)) if scores else 0.0
        result[app] = stats

    return result


# ─── Main Analyze Entry Point ─────────────────────────────────────────────────

def analyze(session_id: str, k: int = None, password: str = "attention_mapper_default") -> dict:
    """
    Full analysis pipeline:
    1. Load snapshots from encrypted DB
    2. Build 30-second windows
    3. K-Means clustering
    4. Label clusters
    5. Compute per-app stats
    6. Save results back to DB
    7. Return dashboard-ready JSON
    """
    db.init_cipher(password)
    db.init_db()

    print(f"\n[ANALYZE] Loading snapshots for session '{session_id}'...")
    snapshots = db.fetch_snapshots(session_id)

    if not snapshots:
        raise ValueError(f"No snapshots found for session '{session_id}'")

    print(f"[ANALYZE] {len(snapshots)} snapshots loaded.")

    # Step 1: Build windows
    windows_df = build_windows(snapshots, window_seconds=30)
    print(f"[ANALYZE] Built {len(windows_df)} 30-second windows.")

    # Step 2: Cluster
    labeled_df, km_model, scaler = run_kmeans(windows_df, k=k)

    # Step 3: Save clusters to DB
    print(f"\n[ANALYZE] Saving clusters to database...")
    for _, row in labeled_df.iterrows():
        db.insert_cluster(
            row["window_start"], row["window_end"],
            int(row["cluster_id"]), row["cluster_label"],
            row["dominant_app"],
            int(row["mouse_sum"]), int(row["key_sum"]),
            int(row["scroll_sum"]), float(row["avg_idle"]),
            session_id
        )

    # Step 4: Per-app stats
    print(f"[ANALYZE] Computing per-app attention stats...")
    app_stats = compute_app_stats(labeled_df)

    for app_name, stats in app_stats.items():
        db.upsert_app_attention(session_id, app_name, stats)

    # Step 5: Build output JSON for dashboard
    timeline = []
    for _, row in labeled_df.iterrows():
        timeline.append({
            "window_start": row["window_start"],
            "window_end": row["window_end"],
            "cluster_id": int(row["cluster_id"]),
            "cluster_label": row["cluster_label"],
            "color": ATTENTION_COLORS.get(row["cluster_label"], "#888"),
            "app": row["dominant_app"],
            "mouse": int(row["mouse_sum"]),
            "keys": int(row["key_sum"]),
            "scroll": int(row["scroll_sum"]),
            "idle": float(row["avg_idle"]),
            "attention_score": float(row["attention_score"]),
        })

    # Label distribution
    label_counts = labeled_df["cluster_label"].value_counts().to_dict()
    total = len(labeled_df)
    distribution = {
        label: {
            "count": count,
            "percent": round(count / total * 100, 1),
            "minutes": round(count * 0.5, 1),
            "color": ATTENTION_COLORS.get(label, "#888"),
        }
        for label, count in label_counts.items()
    }

    # App summary
    app_summary = []
    for app, stats in sorted(app_stats.items(), key=lambda x: -x[1]["total"]):
        app_summary.append({
            "app": app,
            "total_minutes": round(stats["total"] / 60, 1),
            "deep_work_pct": round(stats["deep_work"] / max(stats["total"], 1) * 100, 1),
            "browsing_pct": round(stats["browsing"] / max(stats["total"], 1) * 100, 1),
            "passive_pct": round(stats["passive"] / max(stats["total"], 1) * 100, 1),
            "disengaged_pct": round(stats["disengaged"] / max(stats["total"], 1) * 100, 1),
            "avg_score": round(stats["avg_score"], 3),
            "score_pct": round(stats["avg_score"] * 100, 1),
        })

    overall_score = round(float(labeled_df["attention_score"].mean()) * 100, 1)

    output = {
        "session_id": session_id,
        "generated_at": datetime.now().isoformat(),
        "total_windows": len(labeled_df),
        "total_minutes": round(len(labeled_df) * 0.5, 1),
        "overall_attention_score": overall_score,
        "timeline": timeline,
        "distribution": distribution,
        "app_summary": app_summary,
        "colors": ATTENTION_COLORS,
    }

    # Write JSON for dashboard
    import pathlib
    data_dir = pathlib.Path(__file__).parent / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    out_path = str(data_dir / f"{session_id}_results.json")
    with open(out_path, "w") as f:
        json.dump(output, f, indent=2)

    print(f"\n[ANALYZE] ✓ Done! Results saved to '{out_path}'")
    print(f"[ANALYZE] Overall attention score: {overall_score}/100")
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Attention Analyzer")
    parser.add_argument("--session", type=str, required=True, help="Session ID to analyze")
    parser.add_argument("--k", type=int, default=None, help="Force K clusters (auto if omitted)")
    parser.add_argument("--password", type=str, default="attention_mapper_default")
    args = parser.parse_args()

    result = analyze(args.session, k=args.k, password=args.password)

    print(f"\n{'='*50}")
    print(f"  ATTENTION DISTRIBUTION")
    print(f"{'='*50}")
    for label, info in result["distribution"].items():
        bar = "█" * int(info["percent"] / 5)
        print(f"  {label:<20} {bar:<20} {info['percent']:>5.1f}%  ({info['minutes']}min)")

    print(f"\n  TOP APPS BY TIME:")
    for app in result["app_summary"][:5]:
        print(f"  {app['app'][:25]:<25} {app['total_minutes']:>5.1f}min  score={app['score_pct']}%")