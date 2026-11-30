import json

from analyze import dashboard_export


def _jsonl(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def test_build_exports_rankings_trend_and_collection(tmp_path):
    sig_dir = tmp_path / "signals"
    sig_dir.mkdir()
    _jsonl(sig_dir / "2026-11-20.jsonl", [
        {"source": "reddit", "external_id": "a", "title": "Need boots", "body": "x", "posted_at": "2026-11-17T18:00:00+00:00"},
        {"source": "reddit", "external_id": "b", "title": "Boots again", "body": "y", "posted_at": "2026-11-24T18:00:00+00:00"},
        {"source": "reddit", "external_id": "c", "title": "Dog toy", "body": "z", "posted_at": "2026-11-24T05:00:00+00:00"},
    ])
    root = tmp_path / "results"
    old, new = root / "2026-11-21-interim", root / "2026-11-30"
    for d in (old, new):
        d.mkdir(parents=True)
    opp = {"title": "Winter boots", "cluster_key": "boots", "total_score": 70.0, "mentions": 2, "avg_intent": 3.5,
           "local_mentions": 1, "target_price_cad": "120-150",
           "scores": {"demand": 7, "margin": 7, "gap": 7, "logistics": 7, "compliance": 7},
           "evidence_urls": ["javascript:alert(1)", "https://www.reddit.com/r/x/comments/a/"]}
    toy = dict(opp, title="Dog toys", cluster_key="toys", total_score=60.0)
    (old / "opportunities.json").write_text(json.dumps([toy, opp]))
    (new / "opportunities.json").write_text(json.dumps([opp, toy]))
    pains = [{"signal_id": 0, "cluster_key": "boots", "intent_level": 4, "geo": "calgary", "product_hint": "boots"},
             {"signal_id": 1, "cluster_key": "boots", "intent_level": 3, "geo": "", "product_hint": "boots"},
             {"signal_id": 2, "cluster_key": "toys", "intent_level": 2, "geo": "", "product_hint": "toy"}]
    _jsonl(new / "pain_points.jsonl", pains)
    log = tmp_path / "runs.log"
    log.write_text("2026-11-20T08:38Z\treddit\tok: 10 rows\n2026-11-20T08:38Z\tse\terror: boom\n"
                   "2026-11-21T03:05Z\treddit\tok: 5 rows\n")

    out = dashboard_export.build(new, sig_dir, log)

    r = out["ranking"]["rows"]
    assert [x["cluster"] for x in r] == ["boots", "toys"]
    assert r[0]["change"] == 1 and r[1]["change"] == -1          # moved up one / down one
    assert r[0]["evidence"] == "https://www.reddit.com/r/x/comments/a/"  # non-https links dropped
    p = out["popular"]["rows"]
    assert (p[0]["product"], p[0]["mentions"], p[0]["local"]) == ("Winter boots", 2, 1)
    weeks = {(t["cluster"], t["week"]): t["mentions"] for t in out["trend"]["rows"]}
    assert weeks == {("boots", "2026-11-16"): 1, ("boots", "2026-11-23"): 1, ("toys", "2026-11-23"): 1}
    # 03:05 UTC on 11-21 is 11-20 evening in Calgary; error lines are skipped
    assert out["collection"]["rows"] == [{"date": "2026-11-20", "source": "reddit", "rows": 15}]
    s = out["summary"]["rows"][0]
    assert (s["signals"], s["buying_needs"], s["categories"], s["collection_days"]) == (3, 3, 2, 1)
    assert "def build" in out["summary"]["meta"][0]["value"]
    assert "body" not in json.dumps(out["ranking"]["rows"])
