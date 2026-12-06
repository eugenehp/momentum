"""Writes the film's custom beats (custom/), the recording steps (rec/*.steps.json) and the beats in video.json.

The twin clips form one continuous camera path: each clip starts on the pose the one before it ends on, so the
hard cuts demoreel makes read as match cuts. Fades, the redesign's slow year scrub and the hazard switches are
driven from requestAnimationFrame, like the twin's own flyTo, so the recorder's slowed clock slows them too.

Run from pangeai-video/:  python3 make_beats.py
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

# ---- recording steps
# window.__fx: a dark veil to fade (dip to / from the title cards' ground), a year scrub, and a hazard switch.
# .fx-clean hides the app's chrome for full-frame shots.
FX = ("(() => { const c = window.__city, h = c.hz; c.setScheme('night'); "
      "const css = document.createElement('style'); css.textContent = '.fx-clean .leftcol,.fx-clean .modes,.fx-clean .tally,"
      ".fx-clean #hud,.fx-clean .howto,.fx-clean .card,.fx-clean .model-panel,.fx-clean .model-legend,.fx-clean #__hv_cur{display:none!important}'; document.head.append(css); "
      "const d = document.createElement('div'); d.style.cssText = 'position:fixed;inset:0;background:#0A0B0B;pointer-events:none;z-index:999;opacity:0'; "
      "document.body.append(d); "
      "const tween = (s, f) => { let t0 = null; const st = now => { t0 ??= now; const t = Math.min(1, (now - t0) / (s * 1000)); "
      "f(t * t * (3 - 2 * t)); if (t < 1) requestAnimationFrame(st); }; requestAnimationFrame(st); }; "
      "window.__fx = { dark: o => d.style.opacity = o, fade: (to, s) => { const a = +d.style.opacity; tween(s, e => d.style.opacity = a + (to - a) * e); }, "
      "year: (a, b, s) => tween(s, e => c.glideTo(a + (b - a) * e)), "
      "set: (act, design) => { h.multi = false; h.active = new Set(act); if (design !== undefined) h.setDesign(design); h.recolor(); } }; })()")


def setup(view, act=(), design=False, clean=True, dark=False):
    s = [{"wait": 8}, {"click": "[data-m=map]"}, {"eval": FX},
         {"eval": "window.__city.setMode(4); window.__fx.set(%s, %s)" % (json.dumps(list(act)), str(design).lower())}]
    if clean:
        s.append({"eval": "document.documentElement.classList.add('fx-clean')"})
    if dark:
        s.append({"eval": "window.__fx.dark(1)"})
    if view:
        s.append({"eval": "void window.__city.flyTo(%s, 0.01)" % json.dumps(view)})
    if not any(a.startswith("flood") for a in act):
        # the twin opens with a flood on; switching it off drains the water over several seconds, so wait until dry
        s.append({"eval": "new Promise(r => { const t0 = Date.now(), k = () => { const f = window.__city.flood; "
                          "(!f || f.wet === 0 || Date.now() - t0 > 40000) ? r() : setTimeout(k, 250); }; k(); })"})
    return s + [{"wait": 6}]


def fly(v, t):
    return {"eval": "void window.__city.flyTo(%s, %s)" % (json.dumps(v), t)}


def ev(js):
    return {"eval": js}


# camera poses (metres and degrees, like the twin's URL hash)
HIGH = {"x": -1500, "z": -1500, "distance": 22000, "azimuth": -5, "elevation": 68}
HAVEL = {"x": -600, "z": -200, "distance": 4200, "azimuth": 20, "elevation": 38}
FLOOD = {"x": -600, "z": -200, "distance": 3600, "azimuth": 38, "elevation": 34}
WIDE = {"x": -1500, "z": -1500, "distance": 14000, "azimuth": 30, "elevation": 55}
QUART = {"x": -2500, "z": -6500, "distance": 13000, "azimuth": 15, "elevation": 50}
GREEN = {"x": -600, "z": -200, "distance": 3400, "azimuth": 48, "elevation": 40}
END = {"x": -1500, "z": -2500, "distance": 21000, "azimuth": 70, "elevation": 64}
MODEL = {"x": 3450, "z": 3350, "distance": 2600, "azimuth": 8, "elevation": 52}      # SE: all four rlx classes in the flood and fire zones
MODEL_END = {"x": 3450, "z": 3350, "distance": 2000, "azimuth": 32, "elevation": 46}
MODEL_WIDE = {"x": 2600, "z": 2400, "distance": 6200, "azimuth": 40, "elevation": 55}

steps = {
    # fades up from the name card's dark ground while the camera dives to the Havel
    "flyin": setup(HIGH, dark=True) + [{"start": True}, ev("window.__fx.fade(0, 0.9)"), fly(HAVEL, 4.7), {"wait": 4.8}],
    # the river rises in three steps while the camera orbits low
    "flood": setup(HAVEL) + [{"start": True}, fly(FLOOD, 6.3), {"wait": 0.3}, ev("window.__fx.set(['flood10'])"), {"wait": 1.7},
                             ev("window.__fx.set(['flood100'])"), {"wait": 1.7}, ev("window.__fx.set(['flood500'])"), {"wait": 2.6}],
    # the fire starts and spreads while the camera rises to show its reach
    "wildfire": setup(FLOOD) + [{"start": True}, fly(WIDE, 4.8), {"wait": 0.2}, ev("window.__fx.set(['wildfire'])"), {"wait": 4.6}],
    # the bonus model: what it found standing in the hazard zones from one Sentinel-2 image; pulls back to the wide shot
    # the rlx model's finds (loaded with ?finds) on the dark map (the Sentinel-2 tiles load too late headless), push-in and orbit
    "model": setup(MODEL) + [{"start": True}, fly(MODEL_END, 5.2), {"wait": 5.4}],
    # the same finds on the redesign: most sit on the land the plan clears; pulls back to show the spread
    "model_plan": setup(MODEL_END, design=True) + [{"start": True}, fly(MODEL_WIDE, 4.2), {"wait": 4.3}],
    # 2031: vacated homes sink, the quarters rise (year scrubbed slowly across the change), camera glides to the quarters
    "redesign": setup(WIDE) + [{"start": True}, fly(QUART, 6.8), {"wait": 0.4},
                               ev("window.__fx.set([], true); window.__city.glideTo(2030.9)"), {"wait": 0.4},
                               ev("window.__fx.year(2030.9, 2032, 3.2)"), {"wait": 6}],
    # long hop back to the river: flyTo pulls back mid-flight, then lands on the new wetland
    "green": setup(QUART, design=True) + [{"start": True}, fly(GREEN, 3.8), {"wait": 3.7}],
    # same flood, ending on the exact framing of the first flood shot, like for like
    "flood_again": setup(GREEN, design=True) + [{"start": True}, fly(FLOOD, 5.8), {"wait": 0.3},
                                                ev("window.__fx.set(['flood500'])"), {"wait": 5.4}],
    # same fire, same camera move as the first fire shot
    "fire_again": setup(FLOOD, design=True) + [{"start": True}, fly(WIDE, 5.3), {"wait": 0.2},
                                               ev("window.__fx.set(['wildfire'])"), {"wait": 5.1}],
    # insert: the app itself, a building card with its receipts (UI left on)
    "proof": setup({"x": -900, "z": -700, "distance": 1800, "azimuth": 35, "elevation": 48}, design=True, clean=False)
             + [{"start": True}, {"wait": 0.3},
                # find a building near the middle of the view, glide the pointer to it, pin its card and open the fold
                ev("(() => { const c = window.__city, cur = document.getElementById('__hv_cur'); let hit = null; "
                   "for (let r = 0; r < 400 && !hit; r += 20) for (let a = 0; a < 6.28 && !hit; a += 0.5) { "
                   "const x = 1000 + r * Math.cos(a), y = 450 + r * Math.sin(a), h = c.pickAt(x, y); if (h && h.gid >= 0) hit = [h.gid, x, y]; } "
                   "if (!hit) return; cur.style.transition = 'transform .7s cubic-bezier(.4,0,.2,1)'; "
                   "cur.style.transform = `translate(${hit[1] - 4}px,${hit[2] - 2}px)`; "
                   "setTimeout(() => c.select(hit[0], hit[1], hit[2]), 900); "
                   "setTimeout(() => document.querySelector('#card details')?.setAttribute('open', ''), 1900); })()"),
                {"wait": 4.4}],
    # both worst cases at once on the redesign, camera climbs away, dips to the team card's dark ground
    "finale": setup(WIDE, design=True) + [{"start": True}, ev("window.__fx.set(['flood500', 'wildfire'])"), fly(END, 4.9),
                                          {"wait": 3.8}, ev("window.__fx.fade(1, 0.7)"), {"wait": 0.9}],
}
for k, s in steps.items():
    json.dump(s, open(f"rec/{k}.steps.json", "w"))


def clip(i, cap, sketch, dur):
    return {"id": i, "kind": "clip", "src": f"clips/{i}.mp4", "dur": dur, "frame": "full", "caption": cap, "sketch": sketch}


# ---- legends: the twin's own colours (twin/web/data/potsdam/layers.json categories, app.js ground materials)
FLOOD_WATER = ("#3a78b5", "Flood water on the ground")
DEPTH = [("#5a0f8a", "Over 2 m: upper floors"), ("#c2187a", "0.5–2 m: ground floor"), ("#ff9fc8", "Under 0.5 m: at the door")]
WUI = [("#9b1c1c", "Homes among forest"), ("#e0532b", "Homes next to forest"),
       ("#c9822b", "Homes among grassland"), ("#f2b134", "Homes next to grassland")]
FIRE = [("#ff5a1f", "Ground on fire"), ("#8a776a", "Ground burnt out")]
GROUND = [("#8cc9b0", "Flood plain → wetland"), ("#5f9a63", "Forest plots → forest")]
GRID = [("#e09f00", "Power lines"), ("#7b2cbf", "Substations")]   # INFRA in hazards.js; the purple dots are substations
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


def fmt_js(suffix):
    return "function(v){ return Math.round(v).toLocaleString('en-US') + %s; }" % json.dumps(suffix)


def stat_html(s):
    before = ('<span class="sb">%s</span><span class="sa">→</span>' % f"{s['before']:,}") if "before" in s else ""
    start = s.get("before", 0)
    return ('<div class="full" id="shade"></div><div id="st"><p class="sk"><span class="g">%s</span></p>'
            '<p class="sv">%s<span class="sn g" id="sn">%s</span></p><p class="sl">%s</p><p class="ss">%s</p></div>'
            % (s["kicker"], before, f"{start:,}" + s.get("suffix", ""), s["label"], s["source"]))


def stat_js(s):
    # the number counts from 0 (or from today's value, for a before -> after) to its value; GSAP renders it on every seek
    start = s.get("before", 0)
    return ("show('#st .sk', 0.1); show('#st .sv', 0.2);\n"
            "var sf = %s, so = { v: %s };\n"
            "tl.to(so, { v: %s, duration: 1.4, ease: 'power3.out', onUpdate: function () { document.getElementById('sn').textContent = sf(so.v); } }, 0.35);\n"
            "show('#st .sl', 0.7); show('#st .ss', 1.0);\n" % (fmt_js(s.get("suffix", "")), start, s["value"]))


def twin(i, cap, sketch, dur, groups=(), note="", stat=None):
    """A full-frame twin recording with a big stat (or a caption), like a demoreel "full" clip, plus a legend of the colours on screen."""
    import os, shutil
    ad = f"custom/{i}_assets"
    os.makedirs(ad, exist_ok=True)
    shutil.copy2(f"clips/{i}.mp4", f"{ad}/clip.mp4")
    open(f"custom/{i}.media.html", "w").write(
        '<video id="v" class="clip" src="assets/clip.mp4" data-start="0" data-duration="%s" data-track-index="0" muted playsinline '
        'style="position:absolute;left:0;top:0;width:1920px;height:1080px;object-fit:cover"></video>\n' % dur)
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
    {"id": "name", "kind": "custom", "dur": 3.5, "html": "custom/name.html", "css": "custom/name.css", "js": "custom/name.js",
     "sketch": "dark ground: Potsdam vs the Earth / *203,777* people. Two real hazards. / checked with [PangeAI logo] / receipt"},
    twin("flyin", "Potsdam: 188 km² on *real terrain*.", "fade up from black; camera dives from high above to the Havel", 4,
         [("The grid", GRID)],
         stat=dict(kicker="Potsdam, Germany", value=188, suffix=" km²", label="every building in 3D, live in any modern browser",
                   source="WebGPU, WebGL2 fallback · LGB 1 m terrain · boundary b9bd66a0cd971fbe")),
    twin("flood", "Today: *32,484* people in the worst flood.", "low orbit; water rises out of the Havel: 1-in-10, 1-in-100, 1-in-500", 5.5,
         [("Buildings by flood depth", DEPTH), ("Simulated", [FLOOD_WATER]), ("The grid", GRID)],
         stat=dict(kicker="Today · river flood, 1-in-500 years", value=32484, label="people live in the flood zone",
                   source=SRC_TODAY)),
    twin("wildfire", "Today: *201,632* live where forest meets city.", "fire starts in the forests; camera rises to show its reach", 4.5,
         [("Homes in the wildfire zone", WUI), ("Simulated", FIRE)],
         stat=dict(kicker="Today · wildfire", value=201632, label="people live where homes meet forest and grass",
                   source=SRC_TODAY)),
    twin("model", "From space: *1,484* finds in hazard zones.", "rlx model finds by class, SE Potsdam, push-in and orbit", 4,
         [("What the rlx model finds", RLX)], "From one Sentinel-2 image, nothing else. Lighter: less sure (under 0.9).",
         stat=dict(kicker="Our rlx model · 118,807 weights · one satellite image", value=1484,
                   label="finds in the flood and fire zones · 84.7% of unseen pixels right",
                   source="1,479 of 1,484 on mapped buildings or built-up land (Overture, GHSL) · model/report.json")),
    twin("model_plan", "The model finds what the plan moves.", "the same finds on the redesign's wetland and forest, pulling back", 4,
         [("What the rlx model finds", RLX), ("Redesign 2031", GROUND)],
         stat=dict(kicker="rlx model × Redesign 2031", value=93, suffix="%",
                   label="of the buildings it found stand on land the plan clears (63 of 68)",
                   source="1,299 of 1,484 finds on cleared land · pangeai-video/film_numbers.json")),
    twin("redesign", "2031: *144,656* people move to safe ground.", "flood-plain and forest homes sink, 15 quarters rise near rail", 5.5,
         [("Redesign 2031", GROUND), ("The grid", GRID)],
         stat=dict(kicker="Redesign 2031", value=144656, label="people move to 15 new quarters on safe ground",
                   source=SRC_PLAN)),
    twin("green", "*3,122 ha* of flood plain turns wetland.", "long hop back to the river, lands on the new wetland", 3,
         [("Redesign 2031", GROUND), ("The grid", GRID)],
         stat=dict(kicker="Redesign 2031 · land given back", value=3122, suffix=" ha", label="of flood plain becomes wetland",
                   source="data/projects/design_v2.json")),
    twin("flood_again", "Same flood: *32,484 → 0* people.", "same worst flood on the redesign, framing of the first flood shot", 5,
         [("Redesign 2031", GROUND), ("Simulated", [FLOOD_WATER]), ("The grid", GRID)],
         stat=dict(kicker="Same flood, 1-in-500 · today → 2031", before=32484, value=0, label="people in the flood zone",
                   source=SRC_JUDGED)),
    twin("fire_again", "Same fire: *144,234* fewer in the zone.", "same fire, same rising move as the first fire shot", 4.5,
         [("Homes still in the zone", WUI), ("Redesign 2031", GROUND), ("Simulated", FIRE)],
         stat=dict(kicker="Same wildfire · today → 2031", before=201632, value=57398, label="people in the wildfire zone · 144,234 fewer",
                   source=SRC_JUDGED)),
    twin("finale", "Every worst case on. *Everyone* stays.", "flood + fire together on the redesign; camera climbs away; dips to black", 4.5,
         [("Simulated", [FLOOD_WATER] + FIRE), ("Redesign 2031", GROUND)],
         stat=dict(kicker="Every worst case on · 2031", value=203777, label="residents, every one still housed",
                   source="PangeAI check_city a1064478d4cc99c9 · plan " + "9580d5520d8e91c5")),
    {"id": "team", "kind": "team", "dur": 3.5},
]
json.dump(v, open("video.json", "w"), indent=2, ensure_ascii=False)
print("beats", sum(b["dur"] for b in v["beats"]) + 8, "s with intro and outro")
