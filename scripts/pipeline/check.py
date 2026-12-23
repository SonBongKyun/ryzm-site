"""Validator the routine runs on every LLM output before aggregation.

  python3 scripts/pipeline/check.py claims data/pipeline/claims/<node>.json
      -> exit 0 and prints one claim_id per valid item; exit 2 with the
         problems if the file must be rewritten (the routine retries up to 2x).
  python3 scripts/pipeline/check.py verify data/pipeline/verify_log.json
      -> checks every verdict is {claim_id, verdict: keep|drop, reason}.
  python3 scripts/pipeline/check.py ids
      -> lists claim_id, node, claim and source_url for every claims file,
         i.e. the work list for the Step C verifier.
  python3 scripts/pipeline/check.py dates [git ref, default HEAD]
      -> compares every series, node item, snapshot value and map bubble with that commit;
         exit 2 if any of them now carries an older trading day. Do not commit then.
"""
import glob
import hashlib
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pipeline import common as c  # noqa: E402
from pipeline import sessions  # noqa: E402


def claim_id(it):
    raw = "%s|%s|%s" % (it.get("node_id"), it.get("source_url"), it.get("claim"))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def check_claims(path):
    doc = c.read_json(path)
    if doc is None:
        return ["not valid JSON (or missing)"], []
    node = os.path.splitext(os.path.basename(path))[0]
    errs = c.validate_node(doc, node)
    if isinstance(doc, dict) and isinstance(doc.get("items"), list) and len(doc["items"]) > 3:
        errs.append("at most 3 items per node")
    ids = [claim_id(it) for it in doc.get("items", [])] if not errs else []
    return errs, ids


def check_verify(path):
    doc = c.read_json(path)
    if not isinstance(doc, dict) or not isinstance(doc.get("verdicts"), list):
        return ["verify_log must be {\"run_id\": ..., \"verdicts\": [...]}"]
    errs = []
    for i, v in enumerate(doc["verdicts"]):
        if not isinstance(v, dict):
            errs.append("verdicts[%d] is not an object" % i)
            continue
        if not isinstance(v.get("claim_id"), str) or len(v["claim_id"]) != 12:
            errs.append("verdicts[%d].claim_id must be the 12-char id from check.py ids" % i)
        if v.get("verdict") not in ("keep", "drop"):
            errs.append("verdicts[%d].verdict must be keep or drop" % i)
        if not isinstance(v.get("reason"), str) or not v["reason"].strip():
            errs.append("verdicts[%d].reason is required" % i)
    return errs


DATED = ["data/pipeline/history_full.json", "data/snapshot_history.json", "data/snapshot.json", "data/dashboard_state.json"]
DATED += ["data/nodes/%s%s.json" % (d, n) for d in ("", "_lastgood/") for n in c.NODE_IDS]


def reading_dates(doc):
    """{series key: last trading day} from any of the DATED files."""
    doc = doc or {}
    if isinstance(doc.get("series"), list):
        return {s["key"]: s["history"][-1]["date"] for s in doc["series"] if s.get("history")}
    if isinstance(doc.get("items"), dict):
        return {k: v.get("date") for k, v in doc["items"].items()}
    from pipeline.prepare import CANDIDATES
    keys = {row[0]: row[1] for row in CANDIDATES}
    rows = doc.get("items") or (doc.get("bubble_map") or {}).get("bubbles") or []
    return {keys[r["id"]]: r.get("published_at") for r in rows if r.get("id") in keys}


def went_back(before, after, now=None, complete=True):
    """Readings that moved back in time. complete=False: assets may leave the file (the map shows seven at a time)."""
    old, new = reading_dates(before), reading_dates(after)
    gone = ["%s %s -> missing" % (k, old[k]) for k in sorted(old) if complete and old[k] and not new.get(k)]
    return gone + ["%s %s -> %s" % (k, old[k], new[k]) for k in sorted(old) if new.get(k) and sessions.is_older(k, new[k], old[k], now)]


def check_dates(ref="HEAD"):
    errs = []
    for path in DATED:
        r = subprocess.run(["git", "show", "%s:%s" % (ref, path)], cwd=c.ROOT, capture_output=True)
        if r.returncode:
            if subprocess.run(["git", "rev-parse", "--verify", "-q", ref + "^{commit}"], cwd=c.ROOT, capture_output=True).returncode:
                return ["cannot read git ref %s" % ref]
            continue   # the file is new
        errs += ["%s: %s" % (path, e) for e in went_back(json.loads(r.stdout.decode("utf-8")), c.read_json(os.path.join(c.ROOT, path)),
                                                     complete=not path.endswith("dashboard_state.json"))]
    return errs


def main(argv):
    if len(argv) >= 3 and argv[1] == "claims":
        errs, ids = check_claims(argv[2])
        if errs:
            print("INVALID", argv[2])
            for e in errs:
                print(" -", e)
            return 2
        print("VALID", argv[2])
        for i in ids:
            print(i)
        return 0
    if len(argv) >= 3 and argv[1] == "verify":
        errs = check_verify(argv[2])
        print("INVALID" if errs else "VALID", argv[2])
        for e in errs:
            print(" -", e)
        return 2 if errs else 0
    if len(argv) >= 2 and argv[1] == "dates":
        errs = check_dates(argv[2] if len(argv) > 2 else "HEAD")
        print("DATES_WENT_BACK" if errs else "DATES_OK")
        for e in errs:
            print(" -", e)
        return 2 if errs else 0
    if len(argv) >= 2 and argv[1] == "ids":
        for path in sorted(glob.glob(os.path.join(c.PIPE, "claims", "*.json"))):
            errs, _ = check_claims(path)
            if errs:
                print("# skipped invalid", path)
                continue
            for it in c.read_json(path)["items"]:
                print("%s\t%s\t%s\t%s" % (claim_id(it), it["node_id"], it["claim"], it["source_url"]))
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
