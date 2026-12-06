#!/usr/bin/env python3
"""Formal validation of the submission against the hackathon brief
("Build Hard or Die Trying: Utopia vs the Earth", show.pangeai.com/hackathon-brief/_v6-d8eb67d3).

    python3 scripts/validate.py            all checks that read the repo
    python3 scripts/validate.py --twin     also open the twin headless and play every worst case
    make validate                          the same

Exit code 0 only when every check passes. Standard library only (plus ffprobe for the film and,
with --twin, node + puppeteer-core + Chrome), so anyone can run it on a fresh clone.

What it holds the repo to, rule by rule (the brief's words in quotes):
  repo       "One GitHub repo ... with a README that points to each part"; "if it is not in the repo or
             linked from it, the judges do not see it". Organizers (Discord): "Put the ref(s) in your README,
             with the GeoJSON of the shapes committed in the repo too plus your team/org name so we can find
             your calls"; a section for each judged category
  locks      "Everyone stays": the design houses today's residents exactly; "100,000 people at least,
             and at least two real hazards"; "Worst case only"
  receipts   "Keep every receipt (call_id)"; "We re-run five random numbers from your call log. One made-up
             number zeroes that category." Every logged receipt must have been re-run with the same
             call_id coming back (log/verified/<id>.json), or be marked superseded; every receipt cited
             anywhere must be logged and verified. pangeai_ids.txt (AGENTS.md) lists every logged call_id
             once, one well-formed line each.
  numbers    the README's results are generated from verified receipts only (scripts/report.py); a hand
             edit fails the check
  hazard     "Fewer people and buildings in harm's way than today's city in each worst case, hazard by
             hazard. We re-run it with our tools": the design saved with save_shapes and read with
             read_sites over all of it, both verified. Organizers: "if your changes make any hazard exposure
             greater elsewhere, that would impact your score": no other hazard PangeAI models may rise
  projects   "Each system (power, transport, shade, shelters) cites the numbers that place it"
  twin       "A 3D city you can fly through and click ... every worst case switches on"; the projects the
             README describes are drawn in it (organizers: "add things to the twin, not just the video")
  film       "A one-minute film ... a zipped MP4, or a YouTube link in the README"; organizers: "PangeAI logo
             and intro still needed"
  bonus      (optional, +10) a model on Sentinel-2 scenes from find_scenes, "10 of its finds" checked
  git        committed, with a GitHub remote
"""
import argparse
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOG = ROOT / "log/calls.jsonl"
VERIFIED = ROOT / "log/verified"
RECEIPT = re.compile(r"(?<![0-9a-zA-Z.])[0-9a-f]{16}(?![0-9a-zA-Z.+-])")   # not inside a float like 0.12...e-05
# refs PangeAI returns for saved boundaries and files: not receipts (they are listed in data/boundary/refs.json)
WHERE_RECEIPTS_ARE_CITED = ["README.md", "PROJECTS.md", "log/baseline.md", "data/projects", "twin/web/data/potsdam/hazards.json",
                            "twin/web/hazards.js", "twin/web/tour.js", "twin/crates/pipeline/src/hazards.rs", "scripts"]

results = []


def check(group, name, ok, detail=""):
    results.append((group, name, bool(ok), detail))
    return ok


def load_log():
    entries = []
    for i, line in enumerate(open(LOG), 1):
        if line.strip():
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError as e:
                check("receipts", f"call log line {i} is JSON", False, str(e))
    return entries


def verified(cid):
    p = VERIFIED / f"{cid}.json"
    if not p.exists():
        return None
    v = json.loads(p.read_text())
    return v if v.get("call_id") == cid else None


def known_refs():
    refs = set()
    for p in [ROOT / "data/boundary/refs.json", ROOT / "data/projects/refs.json"]:
        if p.exists():
            refs |= set(json.loads(p.read_text()).keys())
    for e in load_log():
        r = e.get("result") or {}
        for k in ("ref", "file_ref", "shapes_ref"):
            if isinstance(r.get(k), str):
                refs.add(r[k])
    return refs


def files_under(rel):
    p = ROOT / rel
    if p.is_file():
        return [p]
    return [q for q in p.rglob("*") if q.is_file() and q.suffix in (".md", ".json", ".py", ".js", ".rs", ".jsonl", ".txt")] if p.exists() else []


# ------------------------------------------------------------------ checks
def repo():
    readme = ROOT / "README.md"
    if not check("repo", "README.md exists", readme.exists()):
        return
    text = readme.read_text()
    links = re.findall(r"\]\(([^)#\s]+)\)|`((?:data|log|twin|scripts|film|model)/[^`\s]*)`", text)
    paths = {a or b for a, b in links if (a or b) and not (a or b).startswith("http")}
    missing = sorted(p for p in paths if not (ROOT / p.rstrip("/")).exists() and "*" not in p and "<" not in p and "{" not in p)
    check("repo", "every path the README names exists", not missing, ", ".join(missing[:8]))
    for part, pattern in [("code", r"twin/|scripts/"), ("data", r"data/raw"), ("city boundary", r"data/boundary"),
                          ("tool-call log", r"log/calls\.jsonl"), ("digital twin", r"twin/web|Run the twin"), ("film", r"film/|youtu")]:
        check("repo", f"README points to the {part}", re.search(pattern, text), pattern)
    check("repo", "city boundary file", (ROOT / "data/boundary/city.geojson").exists())
    check("repo", "README names the team and the PangeAI organization", re.search(r"\*\*Team [^*]+\*\*", text) and re.search(r"PangeAI organization", text))
    design = ROOT / "data/projects/design.json"
    if design.exists():
        d = json.loads(design.read_text())
        check("repo", "README gives the plan's shapes ref for re-scoring", d.get("shapes_ref") and f"`{d['shapes_ref']}`" in text, d.get("shapes_ref"))
        check("repo", "README links the plan's GeoJSON, committed in the repo", d.get("shapes") and d["shapes"] in text and (ROOT / d["shapes"]).is_file(), d.get("shapes"))
    for section in ("Locks", "Hazard-proof", "Smart", "Sustainable", "Flair", "Bonus"):
        check("repo", f"README has a {section} section", re.search(rf"^##+ .*{section}", text, re.M))
    check("repo", "tool-call log", LOG.exists())
    for coming in re.findall(r"_Coming\.?_|_coming_", text):
        check("repo", "no unfinished sections in the README", False, f"found {coming!r}")
        break
    else:
        check("repo", "no unfinished sections in the README", True)


def receipts():
    entries = load_log()
    ids = [e.get("call_id") for e in entries]
    check("receipts", "call log has entries", entries, f"{len(entries)}")
    check("receipts", "call_ids are unique", len(ids) == len(set(ids)))
    inexact = [e["call_id"] for e in entries if not e.get("superseded") and not e.get("args_exact")]
    check("receipts", "every live receipt is logged with its exact arguments (replayable)", not inexact,
          f"{len(inexact)} hand-logged: {', '.join(inexact[:6])}{'…' if len(inexact) > 6 else ''}")
    noraw = [e["call_id"] for e in entries if not e.get("superseded") and not (ROOT / f"log/raw/{e['call_id']}.json").exists()]
    check("receipts", "every live receipt has its raw reply in log/raw/", not noraw, f"{len(noraw)} missing")
    unverified = [e["call_id"] for e in entries if not e.get("superseded") and not verified(e["call_id"])]
    check("receipts", "every live receipt re-run and verified (same call_id back)", not unverified,
          f"{len(unverified)} not verified: {', '.join(unverified[:6])}{'…' if len(unverified) > 6 else ''}")
    ids_txt = ROOT / "pangeai_ids.txt"
    if check("receipts", "pangeai_ids.txt exists", ids_txt.exists()):
        rows = [l.rstrip("\n").split("\t") for l in ids_txt.read_text().splitlines() if l.strip() and not l.startswith("#")]
        bad = [r[0] for r in rows if len(r) != 5 or r[1] not in ("call", "analysis", "ref")]
        check("receipts", "pangeai_ids.txt: every line is <id> <kind> <tool> <date> <note>", not bad, ", ".join(bad[:5]))
        listed = [r[0] for r in rows]
        dup = sorted({i for i in listed if listed.count(i) > 1})
        check("receipts", "pangeai_ids.txt: every ID once", not dup, ", ".join(dup[:5]))
        unlisted = [i for i in ids if i not in set(listed)]
        check("receipts", "pangeai_ids.txt: every logged call_id is in it", not unlisted, ", ".join(unlisted[:5]))
    for e in entries:
        if e.get("superseded") and not isinstance(e["superseded"], str):
            check("receipts", f"{e['call_id']} says why it is superseded", False)
    live = {e["call_id"] for e in entries if not e.get("superseded")}
    refs = known_refs()
    cited = {}
    for where in WHERE_RECEIPTS_ARE_CITED:
        for f in files_under(where):
            if f.name in ("validate.py",) or "verified" in f.parts:
                continue
            for m in RECEIPT.findall(f.read_text(errors="ignore")):
                if any(c.isalpha() for c in m) and any(c.isdigit() for c in m):
                    cited.setdefault(m, set()).add(str(f.relative_to(ROOT)))
    ghost = {k: v for k, v in cited.items() if k not in live and k not in refs and k not in ids}
    stale = {k: v for k, v in cited.items() if k in ids and k not in live}
    check("receipts", "every receipt cited in the repo is in the call log", not ghost,
          "; ".join(f"{k} in {sorted(v)[0]}" for k, v in list(ghost.items())[:5]))
    check("receipts", "no superseded receipt is still cited", not stale, "; ".join(f"{k} in {sorted(v)[0]}" for k, v in list(stale.items())[:5]))


def locks():
    cc = next((verified(e["call_id"]) for e in load_log() if e.get("tool") == "check_city" and not e.get("superseded")), None)
    if not check("locks", "check_city on the boundary is verified", cc):
        return
    pl = (cc.get("reply") or {}).get("payload") or {}
    pop = pl.get("population_2025") or 0
    check("locks", "100,000 residents or more", pop >= 100_000 and (pl.get("population_check") or {}).get("passes"), f"{pop:,.0f}")
    hz = [h["layer"] for h in pl.get("hazards", []) if h.get("meets_threshold")]
    check("locks", "two or more real hazards", len(hz) >= 2 and (pl.get("hazard_check") or {}).get("passes"), ", ".join(hz))
    design = ROOT / "data/projects/design.json"
    if not check("locks", "the design is declared (data/projects/design.json)", design.exists()):
        return
    d = json.loads(design.read_text())
    shapes = ROOT / d.get("shapes", "")
    if check("locks", "the design's shapes file exists", shapes.is_file(), d.get("shapes")):
        total = sum(f["properties"].get("residents", 0) for f in json.loads(shapes.read_text())["features"])
        check("locks", "everyone stays: the design houses today's residents exactly", abs(total - pop) < 1, f"{total:,.0f} vs {pop:,.0f}")
    layers = set(d.get("worst_case_layers", []))
    check("locks", "worst case only: the design is judged on the worst-case layers", {"flood_river", "wildfire"} <= layers, ", ".join(sorted(layers)))


def hazard_proof():
    design = ROOT / "data/projects/design.json"
    if not design.exists():
        check("hazard", "design declared", False)
        return
    d = json.loads(design.read_text())
    ref = d.get("shapes_ref")
    # follow the append_to chain back from the final ref: every batch must be a logged save_shapes call
    by_ref = {((e.get("result") or {}).get("ref") or (e.get("result") or {}).get("shapes_ref")): e
              for e in load_log() if e.get("tool") == "save_shapes"}
    saved, r = [], ref
    while r in by_ref:
        saved.append(by_ref[r])
        r = (by_ref[r].get("args") or {}).get("append_to")
    n = sum(len(e["args"].get("features", [])) for e in saved)
    shapes_n = len(json.loads((ROOT / d.get("shapes", "")).read_text())["features"]) if (ROOT / d.get("shapes", "")).is_file() else -1
    check("hazard", "the design is saved as a PangeAI ref (save_shapes)", ref and saved and r is None, f"{ref}: {len(saved)} calls")
    check("hazard", "the ref holds every feature of the design", n == shapes_n, f"{n} of {shapes_n}")
    check("hazard", "its save_shapes receipts are verified", saved and all(verified(e["call_id"]) for e in saved))
    reads = d.get("read_sites_calls", [])
    check("hazard", "read_sites over the whole design is logged", reads)
    check("hazard", "and verified", reads and all(verified(c) for c in reads), ", ".join(c for c in reads if not verified(c)))
    totals = d.get("judged_totals") or {}
    cc = next((verified(e["call_id"]) for e in load_log() if e.get("tool") == "check_city" and not e.get("superseded")), None) or {}
    today = {h["layer"]: h for h in ((cc.get("reply") or {}).get("payload") or {}).get("hazards", [])}
    for hz in ("flood_river", "wildfire"):
        t, before = totals.get(hz), today.get(hz) or {}
        if not check("hazard", f"{hz}: design totals present", t):
            continue
        check("hazard", f"{hz}: fewer residents in harm's way than today", t["residents_in_zone"] < before.get("residents_in_zone", 0),
              f"{t['residents_in_zone']:,.1f} vs {before.get('residents_in_zone', 0):,.1f}")
        check("hazard", f"{hz}: less built area in harm's way than today", t["built_m2_in_zone"] < before.get("built_m2_in_zone", 0),
              f"{t['built_m2_in_zone']:,.0f} vs {before.get('built_m2_in_zone', 0):,.0f} m²")
    # the totals must be the sum of the verified read_sites replies, not typed in
    summed = {}
    for c in reads:
        v = verified(c) or {}
        for site in ((v.get("reply") or {}).get("payload") or {}).get("sites", []):
            for hz in ("flood_river", "wildfire"):
                e = (site.get("exposure") or {}).get(hz) or {}
                s = summed.setdefault(hz, {"residents_in_zone": 0.0, "built_m2_in_zone": 0.0})
                s["residents_in_zone"] += e.get("residents_in_zone") or 0
                s["built_m2_in_zone"] += e.get("built_m2_in_zone") or 0
    # no hazard PangeAI models may rise elsewhere: every other layer in the replies against check_city today
    others = {}
    for c in reads:
        for site in (((verified(c) or {}).get("reply") or {}).get("payload") or {}).get("sites", []):
            for hz, e in (site.get("exposure") or {}).items():
                if hz not in ("flood_river", "wildfire") and (e or {}).get("modelled"):
                    others[hz] = others.get(hz, 0.0) + (e.get("residents_in_zone") or 0)
    worse = [f"{hz} {v:,.0f} vs {(today.get(hz) or {}).get('residents_in_zone') or 0:,.0f}" for hz, v in others.items()
             if v > ((today.get(hz) or {}).get("residents_in_zone") or 0) + 0.5]
    check("hazard", "no other hazard puts more residents in harm's way than today", others and not worse,
          "; ".join(worse) or ", ".join(f"{hz} {v:,.0f}" for hz, v in sorted(others.items())))
    for hz, t in totals.items():
        s = summed.get(hz)
        check("hazard", f"{hz}: totals are the sum of the verified read_sites replies", s and abs(s["residents_in_zone"] - t["residents_in_zone"]) < 0.5,
              f"summed {s and round(s['residents_in_zone'], 1)} vs declared {t['residents_in_zone']}")


def projects():
    p = ROOT / "data/projects/projects.json"
    if not check("projects", "data/projects/projects.json exists", p.exists()):
        return
    ps = json.loads(p.read_text())
    for extra in ("resilience.json", "sprinklers.json", "fountains.json", "firesafe.json"):     # scripts/25_resilience.py, scripts/26_sprinklers.py
        if (ROOT / "data/projects" / extra).exists():
            ps += json.loads((ROOT / "data/projects" / extra).read_text())
    systems = {x.get("system") for x in ps}
    for need in ("power", "transport", "shade", "shelters"):
        check("projects", f"a {need} project", need in systems)
    bad = []
    for x in ps:
        for ev in x.get("evidence", []):
            c = ev.get("call_id")
            if c and not verified(c):
                bad.append(f"{x.get('id')}:{c}")
            elif c and ev.get("path"):   # the number must be what the receipt's reply holds at that path
                v = verified(c)["reply"]
                try:
                    for part in ev["path"].split("."):
                        v = v[int(part)] if isinstance(v, list) else v[part]
                except (KeyError, IndexError, ValueError, TypeError):
                    v = "missing"
                if v != ev.get("value") and not (isinstance(v, (int, float)) and isinstance(ev.get("value"), (int, float))
                                                 and abs(v - ev["value"]) <= 1e-6 * max(1, abs(v))):
                    bad.append(f"{x.get('id')}: {ev.get('metric')} is {ev.get('value')}, the receipt says {v}")
            if not c and not (ev.get("source") and ev.get("step")):
                bad.append(f"{x.get('id')}: {ev.get('metric')} has neither a receipt nor a source and step")
    check("projects", "every number in a project has a verified receipt, or a source and step", not bad, "; ".join(bad[:5]))
    nosites = [x.get("id") for x in ps if x.get("sites_file") and not (ROOT / x["sites_file"]).is_file()]
    check("projects", "every project's sites file is in the repo", not nosites, ", ".join(nosites[:5]))
    check("projects", "PROJECTS.md exists", (ROOT / "PROJECTS.md").exists())


def numbers():
    rep = ROOT / "scripts/report.py"
    if not check("numbers", "scripts/report.py exists (README results come from verified receipts)", rep.exists()):
        return
    out = subprocess.run([sys.executable, "-I", str(rep), "--check"], capture_output=True, text=True, cwd=ROOT)
    check("numbers", "README results match what the verified receipts give", out.returncode == 0, (out.stdout + out.stderr).strip()[-300:])
    out = subprocess.run([sys.executable, "-I", str(ROOT / "scripts/receipts.py"), "--check"], capture_output=True, text=True, cwd=ROOT)
    check("numbers", "log/RECEIPTS.md lists every receipt as the log has it (./cli.sh receipts)", out.returncode == 0, (out.stdout + out.stderr).strip()[-300:])


def twin(run):
    data = ROOT / "twin/web/data/potsdam"
    for f in ("index.json", "hazards.json", "hazards.bin", "hex.bin", "layers.json", "terrain.json"):
        check("twin", f"twin data {f}", (data / f).exists())
    # the projects drawn in the twin's overlay (twin/web/overlay.js), from the scripts that place them
    for f, script, key in (("pumps.json", "scripts/twin_pumps.py", "stations"), ("sprinklers.json", "scripts/26_sprinklers.py --twin", "systems"),
                           ("fountains.json", "scripts/27_fountains.py --twin", "fountains"), ("firesafe.json", "scripts/28_firesafe.py --twin", "water")):
        n = len(json.loads((data / f).read_text()).get(key, [])) if (data / f).exists() else 0
        check("twin", f"the twin draws {f} ({script})", n, f"{n} {key}")
    if not run:
        check("twin", "opens and plays every worst case (run with --twin)", True, "skipped")
        return
    out = subprocess.run(["node", str(ROOT / "scripts/twin_check.cjs")], capture_output=True, text=True, cwd=ROOT, timeout=300)
    check("twin", "opens headless, every worst case switches on, no errors", out.returncode == 0, (out.stdout + out.stderr).strip()[-400:])


def film():
    text = (ROOT / "README.md").read_text() if (ROOT / "README.md").exists() else ""
    youtube = re.search(r"https?://(www\.)?(youtube\.com|youtu\.be)/\S+", text)
    zips = list((ROOT / "film").glob("*.zip")) if (ROOT / "film").exists() else []
    if not check("film", "a zipped MP4 in film/ or a YouTube link in the README", zips or youtube):
        return
    vj = ROOT / "pangeai-video/video.json"
    if vj.exists():
        beats = json.loads(vj.read_text()).get("beats", [])[:3]
        intro = any(re.search(r"pangeai|pg-logo", (ROOT / "pangeai-video" / b[k]).read_text(errors="ignore"), re.I)
                    for b in beats for k in ("html", "media") if b.get(k) and (ROOT / "pangeai-video" / b[k]).is_file())
        check("film", "opens with the PangeAI logo and intro", intro, ", ".join(b.get("id", "") for b in beats))
    for z in zips:
        with zipfile.ZipFile(z) as zf:
            mp4 = [n for n in zf.namelist() if n.lower().endswith(".mp4")]
            if not check("film", f"{z.name} holds an MP4", mp4):
                continue
            tmp = ROOT / "film/.validate.mp4"
            tmp.write_bytes(zf.read(mp4[0]))
            try:
                d = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(tmp)],
                                         capture_output=True, text=True).stdout.strip() or 0)
            finally:
                tmp.unlink(missing_ok=True)
            check("film", "one minute at most (55-60 s)", 55 <= d <= 60.05, f"{d:.1f} s")


def bonus():
    m = ROOT / "model"
    finds = m / "finds.geojson"
    if not finds.exists():
        check("bonus", "bonus model (optional, +10)", True, "not attempted")
        return
    scenes = [e for e in load_log() if e.get("tool") == "find_scenes"]
    check("bonus", "Sentinel-2 scenes come from find_scenes (logged)", scenes)
    check("bonus", "and verified", scenes and all(verified(e["call_id"]) for e in scenes))
    n = len(json.loads(finds.read_text())["features"])
    check("bonus", "at least 10 finds for the judges to check", n >= 10, f"{n}")
    check("bonus", "the model's code is in the repo", any(m.glob("*.py")) or any(m.glob("*.ipynb")))


def git():
    def g(*a):
        return subprocess.run(["git", *a], capture_output=True, text=True, cwd=ROOT)
    if not check("git", "is a git repository", g("rev-parse", "--git-dir").returncode == 0):
        return
    check("git", "has commits", g("rev-parse", "HEAD").returncode == 0)
    dirty = [l for l in g("status", "--porcelain").stdout.splitlines() if l.strip()]
    check("git", "everything committed", not dirty, f"{len(dirty)} uncommitted paths")
    check("git", "a GitHub remote", "github.com" in g("remote", "-v").stdout)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--twin", action="store_true", help="also open the twin headless and play every worst case")
    ap.add_argument("--json", action="store_true", help="print the results as JSON")
    ap.add_argument("--online", action="store_true", help="first re-run every logged call against PangeAI (scripts/pangeai.py replay; needs login)")
    a = ap.parse_args()
    if a.online:
        out = subprocess.run([sys.executable, str(ROOT / "scripts/pangeai.py"), "replay"], capture_output=True, text=True, cwd=ROOT)
        print(out.stdout + out.stderr)
        check("receipts", "online replay: every logged call gives back its call_id", out.returncode == 0, "see replay output above")
    for f in (repo, receipts, locks, hazard_proof, projects, numbers, lambda: twin(a.twin), film, bonus, git):
        try:
            f()
        except Exception as e:  # a check that crashes is a failed check
            check(getattr(f, "__name__", "check"), "ran without error", False, repr(e)[:200])
    if a.json:
        print(json.dumps([{"group": g, "check": n, "ok": ok, "detail": d} for g, n, ok, d in results], indent=1))
    else:
        group = None
        for g, n, ok, d in results:
            if g != group:
                print(f"\n{g.upper()}")
                group = g
            print(f"  {'PASS' if ok else 'FAIL'}  {n}{f'  ({d})' if d else ''}")
    failed = [r for r in results if not r[2]]
    print(f"\n{len(results) - len(failed)} passed, {len(failed)} failed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
