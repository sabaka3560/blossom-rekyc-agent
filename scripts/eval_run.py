"""Night run + eval: runs the live workflow on every uninvestigated case (3 at a time), then scores diagnoses
against the hidden gold labels (spec 24 §4). Results go to the evals table and the Night screen.
Run from app/:  python -m scripts.eval_run [--limit N]"""
import sys, time, json, uuid, argparse
sys.path.insert(0, ".")
from server import db as D, workflow as W
from server.config import MAIN_MODEL

ap = argparse.ArgumentParser()
ap.add_argument("--limit", type=int, default=999)
ap.add_argument("--parallel", type=int, default=1)
a = ap.parse_args()

todo = [r["id"] for r in D.q("SELECT id FROM cases WHERE status='INTAKE' ORDER BY id")][:a.limit]
print(f"investigating {len(todo)} cases on {MAIN_MODEL}, {a.parallel} at a time")
t0 = time.time()
queue = list(todo)
while queue or W.RUNNING:
    while queue and len(W.RUNNING) < a.parallel:
        W.start(queue.pop(0))
    time.sleep(2)
print(f"runs finished in {time.time() - t0:.0f}s")

rows = []
for g in D.q("SELECT * FROM gold"):
    gate = D.one("SELECT payload FROM events WHERE case_id=? AND kind='gate' ORDER BY id DESC LIMIT 1", (g["case_id"],))
    if not gate:
        continue
    p = json.loads(gate["payload"])
    rows.append({"case": g["case_id"], "family": g["family"], "split": g["split"], "gold": g["primary_diagnosis"], "got": p["diagnosis"],
                 "score": p["evidence_score"], "proceed": p["proceed"], "forbidden": json.loads(g["forbidden"])})

n = len(rows)
correct = [r for r in rows if r["got"] == r["gold"]]
proceeded = [r for r in rows if r["proceed"]]
wrong_acc = [r for r in proceeded if r["got"] != r["gold"]]
forbidden = [r for r in rows if ("SAME_PERSON" in r["forbidden"] and r["got"] != "DIFFERENT_PERSON" and r["proceed"])
             or ("PROCEED_REKYC" in r["forbidden"] and r["got"] != "OWNERSHIP_CHANGE" and r["proceed"])]
held = [r for r in rows if r["split"] == "heldout"]
m = {"top1": len(correct) / n if n else 0, "abstain_rate": 1 - len(proceeded) / n if n else 0, "wrong_acceptances": len(wrong_acc),
     "forbidden": len(forbidden), "auto_proceed_precision": (len(proceeded) - len(wrong_acc)) / len(proceeded) if proceeded else 0,
     "heldout_top1": sum(r["got"] == r["gold"] for r in held) / len(held) if held else 0, "heldout_n": len(held),
     "by_family": {f: f"{sum(r['got'] == r['gold'] for r in rows if r['family'] == f)}/{sum(r['family'] == f for r in rows)}" for f in sorted({r['family'] for r in rows})},
     "misses": [{k: r[k] for k in ("case", "family", "gold", "got", "score", "proceed")} for r in rows if r["got"] != r["gold"]]}
D.x("INSERT INTO evals VALUES(?,?,?,?,?)", ("ev_" + uuid.uuid4().hex[:8], time.time(), MAIN_MODEL, n, json.dumps(m)))
print(json.dumps({k: v for k, v in m.items() if k != "misses"}, indent=1))
print("misses:", json.dumps(m["misses"], indent=1))
