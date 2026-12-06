"""Writes the film's custom beats (custom/), the recording steps (rec/*.steps.json) and the beats in video.json.

The twin clips form one continuous camera path: each clip starts on the pose the one before it ends on, so the
hard cuts demoreel makes read as match cuts. Fades, the redesign's slow year scrub and the hazard switches are
driven from requestAnimationFrame, like the twin's own flyTo, so the recorder's slowed clock slows them too.
The defence shots (flood_def, fire_def, heat_day) are windows cut out of the twin's own tours instead (TOURS).

A beat can be shorter than its clip (video.json `dur`; the clip keeps its recorded length, CLIP) and plays its start.

Run from pangeai-video/:  python3 make_beats.py      (then rec/record_all.sh, rec/cut_window.sh, python3 build_film.py)
"""
import json
import re

LOGO = open("brand/pangeai-logo-dark.svg").read()   # pangeai.com's logo, white wordmark + brand gradient


def words(t):
    out = []
    for i, part in enumerate(re.split(r"\*(.+?)\*", t)):
        for w in re.findall(r"\s*\S+\s*", part):
            out.append('<span class="w%s">%s</span>' % (" g" if i % 2 else "", w))
    return "".join(out)


# ---- hook: PangeAI's own wildfire footage (the pangeai.com hero video), title over it, dips to the dark ground
open("custom/hook.media.html", "w").write(
    '<video id="bg" class="clip" src="assets/hero_fire.mp4" data-start="0" data-duration="2.5" data-track-index="0" muted playsinline '
    'style="position:absolute;left:0;top:0;width:1920px;height:1080px;object-fit:cover"></video>\n')
open("custom/hook.html", "w").write(
    '<div class="full" id="scrim" style="background:radial-gradient(ellipse 70% 60% at 50% 50%,rgba(10,11,11,.35),rgba(10,11,11,.88))"></div>\n'
    '<div class="stack"><p class="ti" id="ti" style="font-size:140px;text-shadow:0 6px 60px rgba(0,0,0,.65)">'
    + words("What if the *Earth* had a vote?") + '</p></div>\n'
    '<div class="full" id="dip" style="background:#0A0B0B;opacity:0"></div>\n')
open("custom/hook.js", "w").write(
    "tl.fromTo('#bg', { scale: 1.0 }, { scale: 1.06, duration: 2.5, ease: 'none' }, 0);\n"
    "rise('#ti .w', 0.2, 0.08);\n"
    "tl.fromTo('#dip', { opacity: 0 }, { opacity: 1, duration: 0.35, ease: 'power2.in' }, 2.13);\n")

# ---- name: the claim, with the PangeAI mark as its source
open("custom/name.html", "w").write(
    '<div class="glow" id="ga"></div><div class="glow" id="gb"></div>\n<div class="stack">'
    '<p class="eb" id="eb"><span>Potsdam vs the Earth</span></p>'
    '<p class="ti" id="ti" style="font-size:116px">' + words("*203,777* people. Two real hazards.") + '</p>'
    '<div class="sub" id="sub" style="display:flex;align-items:center;justify-content:center;gap:22px">River flood and wildfire, checked with '
    + LOGO + '</div>'
    '<p id="rc" style="font-size:28px;letter-spacing:.06em;color:#fff;opacity:0;font-family:ui-monospace,Menlo,monospace">receipt a1064478d4cc99c9</p>'
    '</div>\n')
open("custom/name.css", "w").write(".pg-logo{height:58px;width:auto;transform:translateY(4px)}\n")
open("custom/name.js", "w").write(
    "tl.fromTo('#ga', { x: 0, y: 0 }, { x: -70, y: 50, duration: 3.5, ease: 'none' }, 0); "
    "tl.fromTo('#gb', { x: 0, y: 0 }, { x: 80, y: -40, duration: 3.5, ease: 'none' }, 0);\n"
    "show('#eb', 0); rise('#ti .w', 0.12, 0.08); show('#sub', 0.9); show('#rc', 1.3);\n")

# ---- team card: demoreel's team card (eyebrow, project, one-liner, names) plus the team's institutions.
# Logos from Wikimedia Commons (public domain files): TUM, MIT, Hasso Plattner Institute; drawn white on the dark ground.
# The authors (../authors.toml, one name per line) sit just above the logos.
_v = json.load(open("video.json"))
AUTHORS = [l.strip() for l in open("../authors.toml") if l.strip() and not l.lstrip().startswith("#")]
open("custom/team.html", "w").write(
    '<div class="glow" id="ga"></div><div class="glow" id="gb"></div>\n<div class="stack" style="gap:30px">'
    '<p class="eb" id="eb"><span>Built at ' + _v["event"] + '</span></p>'
    '<p class="ti" id="ti" style="font-size:140px">' + words("*" + _v["project"] + "*") + '</p>'
    '<p class="sub" id="sub">' + _v["one_liner"] + '</p>'
    '<p class="names" id="nm">' + "".join("<span>%s</span>" % t for t in _v["team"]) + '</p>'
    '<div id="lg"><p id="au">' + "".join("<span>%s</span>" % a for a in AUTHORS) + '</p>'
    '<div id="lgs"><img src="assets/tum.svg" alt="TUM"><img src="assets/mit.svg" alt="MIT">'
    '<img src="assets/hpi.svg" alt="Hasso Plattner Institute"></div></div></div>\n')
open("custom/team.css", "w").write(
    "#lg{display:flex;flex-direction:column;align-items:center;gap:34px;margin-top:10px}"
    "#au{text-align:center;font-size:36px;font-weight:400;line-height:1.3;color:rgba(255,255,255,.78)}"
    "#au span{display:inline-block;margin:0 22px;opacity:0}"
    "#lgs{display:flex;align-items:center;justify-content:center;gap:96px}"
    "#lgs img{height:84px;width:auto;filter:brightness(0) invert(1);opacity:0}\n")
open("custom/team.js", "w").write(
    "tl.fromTo('#ga', { x: 0, y: 0 }, { x: -70, y: 50, duration: 3.5, ease: 'none' }, 0); "
    "tl.fromTo('#gb', { x: 0, y: 0 }, { x: 80, y: -40, duration: 3.5, ease: 'none' }, 0);\n"
    "show('#eb', 0); rise('#ti .w', 0.12, 0.08); show('#sub', 0.7); rise('#nm span', 1.0, 0.14); rise('#au span', 1.15, 0.1);\n"
    "tl.fromTo('#lgs img', { opacity: 0, y: 18 }, { opacity: 1, y: 0, duration: 0.6, ease: O, stagger: 0.12 }, 1.3);\n")


# ---- recording steps
# window.__fx: a dark veil to fade (dip to / from the title cards' ground), a year scrub, and a hazard switch.
# .fx-clean hides the app's chrome for full-frame shots.
FX = ("(() => { const c = window.__city, h = c.hz; c.setScheme('night'); "
      "const css = document.createElement('style'); css.textContent = '.fx-clean .leftcol,.fx-clean .modes,.fx-clean .tally,"
      ".fx-clean #hud,.fx-clean .howto,.fx-clean .card,.fx-nooverlay #overlay,.fx-clean .model-panel,.fx-clean .model-legend,.fx-clean #__hv_cur,"
      ".fx-clean #stage-card,.fx-clean #film-caption{display:none!important}'; document.head.append(css); "
      "const d = document.createElement('div'); d.style.cssText = 'position:fixed;inset:0;background:#0A0B0B;pointer-events:none;z-index:999;opacity:0'; "
      "document.body.append(d); "
      "const tween = (s, f) => { let t0 = null; const st = now => { t0 ??= now; const t = Math.min(1, (now - t0) / (s * 1000)); "
      "f(t * t * (3 - 2 * t)); if (t < 1) requestAnimationFrame(st); }; requestAnimationFrame(st); }; "
      "window.__fx = { dark: o => d.style.opacity = o, fade: (to, s) => { const a = +d.style.opacity; tween(s, e => d.style.opacity = a + (to - a) * e); }, "
      "year: (a, b, s) => tween(s, e => c.glideTo(a + (b - a) * e)), "
      "set: (act, design) => { h.multi = false; h.active = new Set(act); if (design !== undefined) h.setDesign(design); h.recolor(); } }; })()")


def setup(view, act=(), design=False, clean=True, dark=False, overlay=True):
    s = [{"wait": 8}, {"click": "[data-m=map]"}, {"eval": FX},
         {"eval": "window.__city.setMode(4); window.__fx.set(%s, %s)" % (json.dumps(list(act)), str(design).lower())}]
    if clean:
        s.append({"eval": "document.documentElement.classList.add('fx-clean')"})
    if not overlay:   # overlay.js: the movers' arcs and raised infrastructure, kept for the redesign shot only
        s.append({"eval": "document.documentElement.classList.add('fx-nooverlay')"})
    if dark:
        s.append({"eval": "window.__fx.dark(1)"})
    if view:
        s.append({"eval": "void window.__city.flyTo(%s, 0.01)" % json.dumps(view)})
    if not any(a.startswith("flood") for a in act):
        # the twin opens with a flood on; switching it off drains the water over several seconds, so wait until dry
        s.append({"eval": "new Promise(r => { const t0 = Date.now(), k = () => { const f = window.__city.flood; "
                          "(!f || f.wet === 0 || Date.now() - t0 > 40000) ? r() : setTimeout(k, 250); }; k(); })"})
    return s + [{"wait": 6}]


def ev(js):
    return {"eval": js}


# ---- the camera: one continuous path through the film
# Every twin shot is one move from pose A to pose B over T seconds, started LEAD seconds before the clip's cut, so a
# clip opens already moving and is cut while still moving. x, z and elevation ease (sine in-out), distance eases in
# log space with the twin's own pull-back on long hops, and azimuth turns at a constant rate, always the same way
# round, so the orbit never stops. A shot that continues the one before starts on that shot's pose at its cut.
import math

LEAD = 1.0   # seconds of each recording before its cut starts


def pose_at(A, B, T, t):
    u = min(1.0, max(0.0, t / T))
    e = 0.5 - 0.5 * math.cos(math.pi * u)
    hop = math.hypot(B["x"] - A["x"], B["z"] - A["z"])
    mid = math.sqrt(A["distance"] * B["distance"])
    arc = math.log(max(1.0, min(4.0, 0.9 * hop / mid)))
    p = {k: A[k] + (B[k] - A[k]) * e for k in ("x", "z", "elevation")}
    p["azimuth"] = A["azimuth"] + (B["azimuth"] - A["azimuth"]) * u
    p["distance"] = A["distance"] * (B["distance"] / A["distance"]) ** e * math.exp(arc * math.sin(math.pi * e))
    return {k: round(v, 2) for k, v in p.items()}


MOVE_JS = ("(() => { const c = window.__city, R = Math.PI / 180; "
           "window.__fx.pose = p => c.mapCam.setView({ x: p.x, z: p.z, distance: p.distance, azimuth: p.azimuth * R, elevation: p.elevation * R }, true); "
           "window.__fx.move = (A, B, T) => { let t0 = null; const hop = Math.hypot(B.x - A.x, B.z - A.z), mid = Math.sqrt(A.distance * B.distance), "
           "arc = Math.log(Math.max(1, Math.min(4, 0.9 * hop / mid))); const st = now => { t0 ??= now; const u = Math.min(1, (now - t0) / (T * 1000)), "
           "e = 0.5 - 0.5 * Math.cos(Math.PI * u), L = (k) => A[k] + (B[k] - A[k]) * e; "
           "window.__fx.pose({ x: L('x'), z: L('z'), elevation: L('elevation'), azimuth: A.azimuth + (B.azimuth - A.azimuth) * u, "
           "distance: A.distance * Math.pow(B.distance / A.distance, e) * Math.exp(arc * Math.sin(Math.PI * e)) }); "
           "if (u < 1) requestAnimationFrame(st); }; requestAnimationFrame(st); }; })()")


def P(x, z, distance, azimuth, elevation):
    return dict(x=x, z=z, distance=distance, azimuth=azimuth, elevation=elevation)


# (name, A or None to continue from `after`, B as a function of A, T, clip seconds, after)
# Pivots the camera keeps coming back to: St Nikolai church in the old town (building 27446, 63 m, its dome
# easy to spot), the new quarters in the south, and the rlx model's district in the south-east.
CHURCH = (-240, -622)          # bbox centre of building 27446 in twin metres (origin 52.3906 N, 13.0645 E)
QUARTERS = (-2500, -6500)
FINDS = (3450, 3350)
SHOTS = [
    # in: from high over the city straight down onto the church
    ("flyin", P(*CHURCH, 22000, -10, 68), lambda A: P(*CHURCH, 1100, 20, 32), 5.4, 4, None),
    # out: from the church, rising as the river does, to see the water around the old town
    ("flood", None, lambda A: P(-420, -400, 3300, A["azimuth"] + 40, 30), 7.0, 5.5, "flyin"),
    # out: climb away as the fire spreads, to see its reach
    ("wildfire", None, lambda A: P(-1500, -1500, 15000, A["azimuth"] + 22, 56), 6.0, 4.5, "flood"),
    # in: from a district view down to single finds
    ("model", P(*FINDS, 6500, 0, 56), lambda A: P(*FINDS, 1500, 28, 42), 5.5, 4, None),
    # out: the same finds over the cleared land, pulling back to show the spread
    ("model_plan", None, lambda A: P(2600, 2400, 7500, A["azimuth"] + 18, 55), 5.5, 4, "model"),
    # in: from the fire's wide view towards the new quarters while the city changes
    ("redesign", None, lambda A: P(*QUARTERS, 7000, A["azimuth"] + 20, 48), 7.0, 5.5, "wildfire"),
    # hop: pull back mid-flight, then down onto the church again, now with wetland along the river
    ("green", None, lambda A: P(*CHURCH, 1400, A["azimuth"] + 20, 34), 4.5, 3, "redesign"),
    # out: the first flood shot's move again, from the church to the same distance and height
    ("flood_again", None, lambda A: P(-420, -400, 3300, A["azimuth"] + 40, 30), 6.5, 5, "green"),
    # out: the same climb as the first fire shot
    ("fire_again", None, lambda A: P(-1500, -1500, 15000, A["azimuth"] + 22, 56), 6.0, 4.5, "flood_again"),
    # out: both worst cases, climbing away from the whole city
    ("finale", None, lambda A: P(-1500, -2500, 26000, A["azimuth"] + 25, 66), 6.0, 4.5, "fire_again"),
]
CAM = {}
for name, A, Bf, T, dur, after in SHOTS:
    if A is None:
        pA, pB, pT, pdur = CAM[after]
        A = pose_at(pA, pB, pT, LEAD + pdur)
    CAM[name] = (A, Bf(A), T, dur)


def shot(name, events=(), **kw):
    """Steps for one twin shot: set up on pose A, start recording, run the move and the timed events."""
    A, B, T, dur = CAM[name]
    s = setup(None, **kw) + [ev(MOVE_JS), ev("window.__fx.pose(%s)" % json.dumps(A)), {"wait": 1.5},
                             {"start": True}, ev("window.__fx.move(%s, %s, %s)" % (json.dumps(A), json.dumps(B), T))]
    t = 0.0
    for at, js in sorted(events):
        s += [{"wait": round(at - t, 2)}, ev(js)]
        t = at
    return s + [{"wait": round(LEAD + dur + 0.4 - t, 2)}]


steps = {
    # fades up from the name card's dark ground as the cut opens, while the camera dives to the Havel
    "flyin": shot("flyin", [(LEAD - 0.1, "window.__fx.fade(0, 0.9)")], dark=True),
    # the river rises in three steps while the camera orbits low
    "flood": shot("flood", [(0.3, "window.__fx.set(['flood10'])"), (2.0, "window.__fx.set(['flood100'])"),
                            (3.7, "window.__fx.set(['flood500'])")]),
    # the fire starts and spreads while the camera rises to show its reach
    "wildfire": shot("wildfire", [(0.2, "window.__fx.set(['wildfire'])")]),
    # the rlx model's finds (loaded with ?finds) on the dark map (the Sentinel-2 tiles load too late headless)
    "model": shot("model"),
    # the same finds on the redesign: most sit on the land the plan clears; pulls back to show the spread
    "model_plan": shot("model_plan", design=True, overlay=False),
    # 2031: vacated homes sink, the quarters rise (year scrubbed slowly across the change), camera glides to the quarters
    "redesign": shot("redesign", [(0.4, "window.__fx.set([], true); window.__city.glideTo(2030.9)"),
                                  (0.8, "window.__fx.year(2030.9, 2032, 3.2)")]),
    # long hop back to the river, pulling back mid-flight, landing on the new wetland
    "green": shot("green", design=True, overlay=False),
    # same flood on the redesign, framed like the first flood shot
    "flood_again": shot("flood_again", [(0.3, "window.__fx.set(['flood500'])")], design=True),
    # same fire, same rising move as the first fire shot
    "fire_again": shot("fire_again", [(0.2, "window.__fx.set(['wildfire'])")], design=True),
    # both worst cases at once on the redesign, camera climbs away, dips to the team card's dark ground
    "finale": shot("finale", [(0.0, "window.__fx.set(['flood500', 'wildfire'])"), (LEAD + 4.5 - 0.75, "window.__fx.fade(1, 0.7)")],
                   design=True),
}

# the defences, in the twin's own tours (hazards.js play): record the whole tour, then cut a window out of it with
# rec/cut_window.sh <shot> <start> <seconds>. (name, tour, seconds recorded, cut start, clip seconds)
TOURS = [
    # pontoon streets lowered into channels; a low glide past a flood gate and the bank barriers rising
    ("flood_def", "flood", 100, 10.5, 4.5),
    # a low glide along the sprinkler line at the forest edge, jets on; sprayers along a channel
    ("fire_def", "fire", 95, 16.5, 4.5),
    # pontoons lowered on a hot day; a low glide along a channel with boats and vapour over the heat map
    ("heat_day", "heat", 105, 84.0, 4.5),
]
for name, tour, secs, at, dur in TOURS:
    steps[name] = [{"wait": 8}, {"click": "[data-m=map]"}, {"eval": FX}, ev("window.__city.setMode(4)"),
                   ev("document.documentElement.classList.add('fx-clean')"), {"wait": 3},
                   {"start": True}, ev("window.__city.hz.play(%s)" % json.dumps(tour).replace('"', "'")), {"wait": secs}]
for k, s in steps.items():
    json.dump(s, open(f"rec/{k}.steps.json", "w"))
# each clip's length as cut (record_all.sh, rec/cut_window.sh): a beat can be shorter, and plays the clip's start
CLIP = {**{k: c[3] for k, c in CAM.items()}, **{t[0]: t[4] for t in TOURS}}


def clip(i, cap, sketch, dur):
    return {"id": i, "kind": "clip", "src": f"clips/{i}.mp4", "dur": dur, "frame": "full", "caption": cap, "sketch": sketch}


# ---- legends: the twin's own colours (twin/web/data/potsdam/layers.json categories, app.js ground materials)
FLOOD_WATER = ("#3a78b5", "Flood water on the ground")
DEPTH = [("#5a0f8a", "Over 2 m: upper floors"), ("#c2187a", "0.5–2 m: ground floor"), ("#ff9fc8", "Under 0.5 m: at the door")]
WUI = [("#9b1c1c", "Homes among forest"), ("#e0532b", "Homes next to forest"),
       ("#c9822b", "Homes among grassland"), ("#f2b134", "Homes next to grassland")]
FIRE = [("#ff5a1f", "Ground on fire"), ("#8a776a", "Ground burnt out")]
GROUND = [("#8cc9b0", "Flood plain → wetland"), ("#5f9a63", "Forest plots → forest")]
GRID = [("#e09f00", "Power lines"), ("#7b2cbf", "Substations")]
MOVES = [("#7c3aed", "Where people move (illustrative)")]   # overlay.js .mv
SUB_RISK = ("#b4232a", "Substation the flood reaches")       # overlay.js .sub.risk (today)
SUB_SAFE = ("#2d8a5b", "Substation raised on a plinth")      # overlay.js .sub.safe (redesign)
DRAIN_PUMPS = ("#1d6fd1", "Drainage pumping station")           # overlay.js .pump (redesign, flood on)
SPRINKLERS = [("#22d3ee", "Sprinkler line on the forest edge"), ("#0e7490", "Sprinkler pumps")]   # overlay.js, wildfire in Redesign   # INFRA in hazards.js; the purple dots are substations
FIRESAFE = [("#1e293b", "Smoke-camera tower"), ("#1e3a8a", "Firefighting water")]   # overlay.js .tower, .fw (scripts/28_firesafe.py)
PONTOONS = [("#3a78b5", "Lowered into channels"), ("#2a9d55", "Flood gate open"), ("#d62828", "Flood gate shut")]   # the flood tour's streets and gates
RLX = [("#e63946", "Buildings · 68"), ("#8338ec", "Liveable: paved, streets, yards · 71"),
       ("#ffbe0b", "Building sites · 6"), ("#06d6a0", "Parks and green near homes · 1,339")]   # model-finds.js FIND_CLASSES; lighter = less sure
LEGEND_CSS = (
    "#lg{position:absolute;left:64px;top:60px;padding:22px 28px 18px;border-radius:18px;background:rgba(10,11,11,.74);"
    "box-shadow:0 0 0 1px rgba(255,255,255,.10),0 20px 60px rgba(0,0,0,.35);opacity:0}"
    ".lgh{font-size:19px;font-weight:600;letter-spacing:.14em;text-transform:uppercase;margin:0 0 8px}"
    ".lgh+.lgi{margin-top:0}.lgg+.lgg{margin-top:16px}"
    ".lgi{display:flex;align-items:center;gap:14px;font-size:25px;font-weight:450;line-height:1.6;color:#fff}"
    ".lgn{margin-top:14px;font-size:20px;line-height:1.4;color:#fff;max-width:420px}"
    ".lgi i{width:22px;height:22px;border-radius:6px;flex:none;box-shadow:0 0 0 1px rgba(255,255,255,.18)}\n")


def legend_html(groups, note=""):
    out = '<div id="lg">'
    for head, items in groups:
        out += '<div class="lgg"><p class="lgh"><span class="g">%s</span></p>' % head
        out += "".join('<p class="lgi"><i style="background:%s"></i>%s</p>' % (c, n) for c, n in items) + "</div>"
    if note:
        out += '<p class="lgn">%s</p>' % note
    return out + "</div>"


# ---- stats: one big number per shot, bottom left, with what it counts and where it comes from
STAT_CSS = (
    "#shade{background:radial-gradient(ellipse 62% 70% at 0% 100%,rgba(8,12,12,.92),rgba(8,12,12,.55) 45%,rgba(8,12,12,0) 75%)}"
    "#st{position:absolute;left:56px;bottom:52px;max-width:1340px;padding:26px 40px 26px 34px;border-radius:22px;background:rgba(10,11,11,.80);box-shadow:0 0 0 1px rgba(255,255,255,.10),0 24px 70px rgba(0,0,0,.45)}"
    ".sk{font-size:26px;font-weight:600;letter-spacing:.16em;text-transform:uppercase;margin:0 0 2px;opacity:0}"
    ".sv{display:flex;align-items:baseline;gap:30px;line-height:1;margin:0;opacity:0}"
    ".sn{font-size:168px;font-weight:600;letter-spacing:-.035em;font-variant-numeric:tabular-nums;padding:.08em 0 .12em}"
    ".sb{font-size:84px;font-weight:500;letter-spacing:-.02em;font-variant-numeric:tabular-nums;text-decoration:line-through;"
    "text-decoration-thickness:6px}"
    ".sa{font-size:84px;font-weight:400}"
    ".sl{font-size:44px;font-weight:500;letter-spacing:-.01em;margin:6px 0 0;opacity:0}"
    ".ss{font-size:21px;letter-spacing:.04em;margin:16px 0 0;font-family:ui-monospace,Menlo,monospace;opacity:0}\n")


def fmt_js(suffix, decimals=0):
    if decimals:
        return "function(v){ return v.toFixed(%d) + '%s'; }" % (decimals, suffix)
    return "function(v){ return Math.round(v).toLocaleString('en-US') + %s; }" % json.dumps(suffix)


def stat_html(s):
    before = ('<span class="sb">%s</span><span class="sa">→</span>' % f"{s['before']:,}") if "before" in s else ""
    start = s.get("before", 0)
    shown = f"{start:.{s['decimals']}f}" if s.get("decimals") else f"{start:,}"
    return ('<div class="full" id="shade"></div><div id="st"><p class="sk"><span class="g">%s</span></p>'
            '<p class="sv">%s<span class="sn g" id="sn">%s</span></p><p class="sl">%s</p><p class="ss">%s</p></div>'
            % (s["kicker"], before, shown + s.get("suffix", ""), s["label"], s["source"]))


def stat_js(s):
    # the number counts from 0 (or from today's value, for a before -> after) to its value; GSAP renders it on every seek
    start = s.get("before", 0)
    return ("show('#st .sk', 0.1); show('#st .sv', 0.2);\n"
            "var sf = %s, so = { v: %s };\n"
            "tl.to(so, { v: %s, duration: 1.4, ease: 'power3.out', onUpdate: function () { document.getElementById('sn').textContent = sf(so.v); } }, 0.35);\n"
            "show('#st .sl', 0.7); show('#st .ss', 1.0);\n" % (fmt_js(s.get("suffix", ""), s.get("decimals", 0)), start, s["value"]))


def twin(i, cap, sketch, dur, groups=(), note="", stat=None, out=False):
    """A full-frame twin recording with a big stat (or a caption), like a demoreel "full" clip, plus a legend of the colours on screen.
    dur is the beat; the clip (and its dip to black, with out) keeps its own length, CLIP."""
    import os, shutil
    cut = CLIP[i]
    ad = f"custom/{i}_assets"
    os.makedirs(ad, exist_ok=True)
    shutil.copy2(f"clips/{i}.mp4", f"{ad}/clip.mp4")
    open(f"custom/{i}.media.html", "w").write(
        '<video id="v" class="clip" src="assets/clip.mp4" data-start="0" data-duration="%s" data-track-index="0" muted playsinline '
        'style="position:absolute;left:0;top:0;width:1920px;height:1080px;object-fit:cover"></video>\n' % cut)
    if stat:
        html, js = stat_html(stat), stat_js(stat)
    else:
        html = ('<div class="full" style="background:linear-gradient(180deg,rgba(8,12,12,0) 48%,rgba(8,12,12,.55) 72%,rgba(8,12,12,.92))"></div>'
                '<p class="cap" id="cap" style="top:930px;text-shadow:0 2px 24px rgba(0,0,0,.5)">'
                + words(cap).replace('class="w', 'style="opacity:1" class="w') + '</p>')
        js = "show('#cap', 0.15);\n"
    if groups:
        html += legend_html(groups, note)
        js += "show('#lg', 0.3); tl.fromTo('#lg .lgi', { opacity: 0, x: -12 }, { opacity: 1, x: 0, duration: 0.45, ease: O, stagger: 0.06 }, 0.45);\n"
    if out:   # the clip dips to black at its end: take the graphics down with it
        js += "tl.to(['#st', '#lg', '#shade'], { opacity: 0, duration: 0.6, ease: 'power2.in' }, %s);\n" % round(cut - 0.75, 2)
    open(f"custom/{i}.html", "w").write(html + "\n")
    open(f"custom/{i}.css", "w").write(LEGEND_CSS + STAT_CSS)
    open(f"custom/{i}.js", "w").write(js)
    return {"id": i, "kind": "custom", "dur": dur, "html": f"custom/{i}.html", "css": f"custom/{i}.css", "js": f"custom/{i}.js",
            "media": f"custom/{i}.media.html", "assets": ad, "caption": cap, "sketch": sketch}


# where each stat comes from (receipts in pangeai_ids.txt and data/projects/design.json)
SRC_TODAY = "PangeAI check_city · receipt a1064478d4cc99c9"
SRC_PLAN = "PangeAI read_sites · plan 9580d5520d8e91c5"
SRC_JUDGED = "PangeAI read_sites · receipts from 1ebd7452ffe51ca2"
v = json.load(open("video.json"))
v["beats"] = [
    {"id": "hook", "kind": "custom", "dur": 2.5, "html": "custom/hook.html", "js": "custom/hook.js", "media": "custom/hook.media.html",
     "assets": "custom/hook_assets", "sketch": "PangeAI's own wildfire footage (pangeai.com hero), slow push; title rises; dips to black"},
    {"id": "name", "kind": "custom", "dur": 3, "html": "custom/name.html", "css": "custom/name.css", "js": "custom/name.js",
     "sketch": "dark ground: Potsdam vs the Earth / *203,777* people. Two real hazards. / checked with [PangeAI logo] / receipt"},
    twin("flyin", "Potsdam: 188 km² on *real terrain*.", "fade up from black; camera dives from high above to the Havel", 3.5,
         [("The grid", GRID)],
         stat=dict(kicker="Potsdam, Germany", value=188, suffix=" km²", label="every building in 3D, live in any modern browser",
                   source="WebGPU, WebGL2 fallback · LGB 1 m terrain · boundary b9bd66a0cd971fbe")),
    twin("flood", "Today: *32,484* people in the worst flood.", "low orbit; water rises out of the Havel: 1-in-10, 1-in-100, 1-in-500", 5,
         [("Buildings by flood depth", DEPTH), ("Simulated", [FLOOD_WATER]), ("The grid", GRID + [SUB_RISK])],
         stat=dict(kicker="Today · river flood, 1-in-500 years", value=32484, label="people live in the flood zone",
                   source=SRC_TODAY)),
    twin("wildfire", "Today: *201,632* live where forest meets city.", "fire starts in the forests; camera rises to show its reach", 4,
         [("Homes in the wildfire zone", WUI), ("Simulated", FIRE)],
         stat=dict(kicker="Today · wildfire", value=201632, label="people live where homes meet forest and grass",
                   source=SRC_TODAY)),
    twin("model", "From space: *1,484* finds in hazard zones.", "rlx model finds by class, SE Potsdam, push-in and orbit", 3.5,
         [("What the rlx model finds", RLX)], "From one Sentinel-2 image, nothing else. Lighter: less sure (under 0.9).",
         stat=dict(kicker="Our rlx model · 118,807 weights · one satellite image", value=1484,
                   label="finds in the flood and fire zones · 84.7% of unseen pixels right",
                   source="1,479 of 1,484 on mapped buildings or built-up land (Overture, GHSL) · model/report.json")),
    # not in the cut any more, but still recorded: model_plan (the finds on the cleared land, 93% of the buildings it
    # found) and green (3,122 ha of wetland; it carries the camera from redesign to flood_again)
    twin("redesign", "2031: *144,656* people move to safe ground.", "flood-plain and forest homes sink, 15 quarters rise near rail", 5,
         [("Redesign 2031", GROUND + MOVES), ("The grid", GRID)],
         stat=dict(kicker="Redesign 2031", value=144656, label="people move to 15 new quarters on safe ground",
                   source=SRC_PLAN)),
    twin("flood_again", "Same flood: *32,484 → 0* people.", "same worst flood on the redesign, framing of the first flood shot", 4.5,
         [("Redesign 2031", GROUND), ("Simulated", [FLOOD_WATER]), ("The grid", GRID + [SUB_SAFE, DRAIN_PUMPS])],
         stat=dict(kicker="Same flood, 1-in-500 · today → 2031", before=32484, value=0, label="people in the flood zone",
                   source=SRC_JUDGED)),
    # the defences' own numbers, read off the twin's simulations (its canal and sprinkler panels)
    twin("flood_def", "Barriers hold: *1,358 ha* flooded, not 2,044.",
         "pontoon streets lowered into channels; low glide past a flood gate and the bank barriers rising", 4.5,
         [("Pontoon streets", PONTOONS)],
         stat=dict(kicker="1-in-500 flood · gates and bank barriers", before=2044, value=1358, label="hectares flooded",
                   source="Simulated in the twin · 1,309 of 1,629 bank edges hold")),
    twin("fire_again", "Same fire: *144,234* fewer in the zone.", "same fire, same rising move as the first fire shot", 4,
         [("Homes still in the zone", WUI), ("Redesign 2031", GROUND + SPRINKLERS + FIRESAFE), ("Simulated", FIRE)],
         stat=dict(kicker="Same wildfire · today → 2031", before=201632, value=57398, label="people in the wildfire zone · 144,234 fewer",
                   source=SRC_JUDGED)),
    twin("fire_def", "Sprinkler lines: the fire reaches *no* homes.",
         "low glide along the sprinkler line at the forest edge, jets on; sprayers along a channel", 4.5,
         [("Simulated", FIRE)],
         stat=dict(kicker="Wildfire · sprinkler lines and sprayers", before=6837, value=0, label="hexes with homes the fire reaches",
                   source="Simulated in the twin · 2,594 sprinkler edges")),
    twin("heat_day", "Hot day: channels cool the air *0.6 K*.",
         "pontoons lowered on a hot day; low glide along a channel with boats and vapour over the heat map", 4,
         stat=dict(kicker="Hot day · 15:00 · 36 °C", value=0.6, decimals=1, suffix=" K", label="cooler along the channels than with streets",
                   source="Simulated in the twin · Penman open-water evaporation")),
    twin("finale", "Every worst case on. *Everyone* stays.", "flood + fire together on the redesign; camera climbs away; dips to black", 4,
         [("Simulated", [FLOOD_WATER] + FIRE), ("Redesign 2031", GROUND + [DRAIN_PUMPS])],
         stat=dict(kicker="Every worst case on · 2031", value=203777, label="residents, every one still housed",
                   source="PangeAI check_city a1064478d4cc99c9 · plan " + "9580d5520d8e91c5"), out=True),
    {"id": "team", "kind": "custom", "dur": 3.5, "html": "custom/team.html", "css": "custom/team.css", "js": "custom/team.js",
     "assets": "custom/team_assets", "sketch": "team card: project, one-liner, Team Ambrosia, authors over TUM / MIT / HPI logos"},
]
open("video.json", "w").write(json.dumps(v, indent=2, ensure_ascii=False) + "\n")
# the film adds build_film.py's intro and outro (INTRO_D, OUTRO_D) and a little more; ./cli.sh validate checks the
# built film against the brief's 60 s (these beats came out at 59.4 s)
print("beats", sum(b["dur"] for b in v["beats"]), "s; the film is longer: build it and run ./cli.sh validate (60 s at most)")
