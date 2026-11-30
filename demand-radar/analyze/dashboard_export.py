#!/usr/bin/env python3
"""Export one analysis run as the small JSON files the Demand Radar dashboard reads.

  python3 -m analyze.dashboard_export --results ../demand-data/results/2026-11-30 \
      --signals ../demand-data/signals --runs-log ../demand-data/runs.log --out dash-out/

Writes ranking.json, popular.json, trend.json, collection.json and summary.json, each {rows, meta}.
Rows hold product titles, counts, scores and post links, never post text or usernames.
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .pipeline import load_signals

TZ = ZoneInfo("America/Edmonton")
HERE = Path(__file__).resolve()


def _merged_signals(signals_dir: Path, tmp: Path) -> list[dict]:
    """Rebuild the signal list in the same order the pipeline used, so signal_id lines up."""
    files = sorted(signals_dir.glob("*.jsonl"))
    tmp.write_text("".join(f.read_text(encoding="utf-8") for f in files), encoding="utf-8")
    try:
        return load_signals(tmp)
    finally:
        tmp.unlink()


def _day(ts) -> str | None:
    if not ts:
        return None
    return datetime.fromisoformat(str(ts).replace("Z", "+00:00")).astimezone(TZ).strftime("%Y-%m-%d")


def _week(day: str) -> str:
    d = datetime.strptime(day, "%Y-%m-%d")
    monday = d.toordinal() - d.weekday()
    return datetime.fromordinal(monday).strftime("%Y-%m-%d")


def previous_ranks(results_root: Path, current: Path) -> dict[str, int]:
    """Rank of each cluster in the most recent earlier run, for the change column."""
    earlier = sorted(p for p in results_root.iterdir() if p.is_dir() and p.name < current.name
                     and (p / "opportunities.json").exists())
    if not earlier:
        return {}
    opps = json.loads((earlier[-1] / "opportunities.json").read_text(encoding="utf-8"))
    return {o["cluster_key"]: i for i, o in enumerate(opps, 1)}


def build(results: Path, signals_dir: Path, runs_log: Path, top_popular: int = 15, top_trend: int = 5) -> dict:
    opps = json.loads((results / "opportunities.json").read_text(encoding="utf-8"))
    pains = [json.loads(l) for l in (results / "pain_points.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    signals = _merged_signals(signals_dir, results / "_dash_tmp.jsonl")
    by_id = {s["signal_id"]: s for s in signals}
    prev = previous_ranks(results.parent, results)

    ranking = []
    for i, o in enumerate(opps, 1):
        s = o["scores"]
        was = prev.get(o["cluster_key"])
        ranking.append({
            "rank": i, "title": o["title"], "cluster": o["cluster_key"], "score": o["total_score"],
            "mentions": o["mentions"], "intent": o["avg_intent"], "local": o["local_mentions"],
            "price_cad": o["target_price_cad"], "demand": s["demand"], "margin": s["margin"], "gap": s["gap"],
            "logistics": s["logistics"], "compliance": s["compliance"],
            "change": (was - i) if was else None,
            "evidence": next((u for u in o.get("evidence_urls") or [] if u.startswith("https://")), None),
        })

    groups = defaultdict(list)
    for p in pains:
        groups[p["cluster_key"]].append(p)
    titles = {o["cluster_key"]: o["title"] for o in opps}
    popular = []
    for i, (key, ps) in enumerate(sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:top_popular], 1):
        hint = Counter(p["product_hint"] for p in ps if p["product_hint"]).most_common(1)
        label = titles.get(key) or (hint[0][0] if hint else key.replace("-", " "))
        popular.append({"rank": i, "product": label[:80], "cluster": key, "mentions": len(ps),
                        "intent": round(sum(p["intent_level"] for p in ps) / len(ps), 2),
                        "local": sum(p["geo"] in ("calgary", "alberta") for p in ps),
                        "scored": key in titles})

    days_all = [d for d in (_day(p.get("posted_at") or by_id.get(p["signal_id"], {}).get("posted_at")) for p in pains) if d]
    cutoff = _week(max(days_all)) if days_all else None
    trend = []
    for row in popular[:top_trend]:
        weeks = Counter()
        for p in groups[row["cluster"]]:
            day = _day((p.get("posted_at") or by_id.get(p["signal_id"], {}).get("posted_at")))
            # last 8 weeks only: Stack Exchange questions can be months old
            if day and (datetime.strptime(cutoff, "%Y-%m-%d") - datetime.strptime(_week(day), "%Y-%m-%d")).days < 56:
                weeks[_week(day)] += 1
        trend += [{"week": w, "product": row["product"], "cluster": row["cluster"], "mentions": n}
                  for w, n in sorted(weeks.items())]

    collection = defaultdict(int)
    for line in runs_log.read_text(encoding="utf-8").splitlines():
        parts = line.split("\t")
        m = re.match(r"ok: (\d+) rows", parts[2]) if len(parts) == 3 else None
        if m:
            collection[(_day(parts[0].replace("Z", ":00+00:00")), parts[1])] += int(m.group(1))
    collection_rows = [{"date": d, "source": s, "rows": n} for (d, s), n in sorted(collection.items())]

    days = sorted({r["date"] for r in collection_rows})
    # Stack Exchange is searched a year back, so the posting window is taken from the daily sources
    posted = sorted(d for d in (_day(s.get("posted_at")) for s in signals if not s["source"].startswith("stackexchange")) if d)
    summary = [{
        "signals": len(signals), "buying_needs": len(pains), "categories": len(groups),
        "first_post": posted[0] if posted else None, "last_post": posted[-1] if posted else None,
        "collection_days": len(days), "analysis": results.name,
        "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }]

    code = HERE.read_text(encoding="utf-8")
    meta = [{"label": "Exported by", "value": code, "type": "code", "lang": "python"},
            {"label": "Analysis run", "value": results.name},
            {"label": "Inputs", "value": "opportunities.json, pain_points.jsonl, signals/*.jsonl, runs.log"}]
    return {name: {"rows": rows, "meta": meta} for name, rows in
            (("ranking", ranking), ("popular", popular), ("trend", trend),
             ("collection", collection_rows), ("summary", summary))}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--results", type=Path, required=True)
    ap.add_argument("--signals", type=Path, required=True)
    ap.add_argument("--runs-log", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    for name, doc in build(args.results, args.signals, args.runs_log).items():
        (args.out / f"{name}.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        print(f"{name}.json: {len(doc['rows'])} rows")


if __name__ == "__main__":
    main()
