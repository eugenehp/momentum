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
    '<video id="bg" class="clip" src="assets/hero_fire.mp4" data-start="0" data-duration="3" data-track-index="0" muted playsinline '
    'style="position:absolute;left:0;top:0;width:1920px;height:1080px;object-fit:cover"></video>\n')
open("custom/hook.html", "w").write(
    '<div class="full" id="scrim" style="background:radial-gradient(ellipse 70% 60% at 50% 50%,rgba(10,11,11,.35),rgba(10,11,11,.88))"></div>\n'
    '<div class="stack"><p class="ti" id="ti" style="font-size:140px;text-shadow:0 6px 60px rgba(0,0,0,.65)">'
    + words("What if the *Earth* had a vote?") + '</p></div>\n'
    '<div class="full" id="dip" style="background:#0A0B0B;opacity:0"></div>\n')
open("custom/hook.js", "w").write(
    "tl.fromTo('#bg', { scale: 1.0 }, { scale: 1.07, duration: 3, ease: 'none' }, 0);\n"
    "rise('#ti .w', 0.2, 0.08);\n"
    "tl.fromTo('#dip', { opacity: 0 }, { opacity: 1, duration: 0.4, ease: 'power2.in' }, 2.58);\n")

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
      ".fx-clean #hud,.fx-clean .howto,.fx-clean .card,.fx-clean #__hv_cur{display:none!important}'; document.head.append(css); "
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

steps = {
    # fades up from the name card's dark ground while the camera dives to the Havel
    "flyin": setup(HIGH, dark=True) + [{"start": True}, ev("window.__fx.fade(0, 0.9)"), fly(HAVEL, 4.7), {"wait": 4.8}],
    # the river rises in three steps while the camera orbits low
    "flood": setup(HAVEL) + [{"start": True}, fly(FLOOD, 6.3), {"wait": 0.3}, ev("window.__fx.set(['flood10'])"), {"wait": 1.7},
                             ev("window.__fx.set(['flood100'])"), {"wait": 1.7}, ev("window.__fx.set(['flood500'])"), {"wait": 2.6}],
    # the fire starts and spreads while the camera rises to show its reach
    "wildfire": setup(FLOOD) + [{"start": True}, fly(WIDE, 4.8), {"wait": 0.2}, ev("window.__fx.set(['wildfire'])"), {"wait": 4.6}],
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


v = json.load(open("video.json"))
v["beats"] = [
    {"id": "hook", "kind": "custom", "dur": 3, "html": "custom/hook.html", "js": "custom/hook.js", "media": "custom/hook.media.html",
     "assets": "custom/hook_assets", "sketch": "PangeAI's own wildfire footage (pangeai.com hero), slow push; title rises; dips to black"},
    {"id": "name", "kind": "custom", "dur": 3.5, "html": "custom/name.html", "css": "custom/name.css", "js": "custom/name.js",
     "sketch": "dark ground: Potsdam vs the Earth / *203,777* people. Two real hazards. / checked with [PangeAI logo] / receipt"},
    clip("flyin", "Potsdam: 53,634 buildings on *real terrain*.", "fade up from black; camera dives from high above to the Havel; night sky, aerial photos", 4),
    clip("flood", "Today: *32,484* people in the worst flood.", "low orbit; water rises out of the Havel: 1-in-10, 1-in-100, 1-in-500", 6),
    clip("wildfire", "Today: *201,632* live where forest meets city.", "flood clears, fire starts in the forests; camera rises to show its reach", 4.5),
    clip("redesign", "2031: *79,679* people move to safe ground.", "same wide shot: flood-plain and forest homes sink, 14 quarters rise near rail; glide south", 6.5),
    clip("green", "*3,122 ha* of flood plain turns wetland.", "long hop back to the river, lands on the new wetland", 3.5),
    clip("flood_again", "Same flood: *32,484 → 0* people.", "same worst flood, ends on the exact framing of the first flood shot", 5.5),
    clip("fire_again", "Same fire: *80,464* fewer in the zone.", "same fire, same rising move as the first fire shot", 5),
    clip("proof", "Every building opens to its *PangeAI data*.", "the app's own panel: click a building, card with every PangeAI value and receipt", 4),
    clip("finale", "Every worst case on. *Everyone* stays.", "flood + fire together on the redesign; camera climbs away; dips to black", 4.5),
    {"id": "team", "kind": "team", "dur": 3.5},
]
json.dump(v, open("video.json", "w"), indent=2, ensure_ascii=False)
print("beats", sum(b["dur"] for b in v["beats"]) + 8, "s with intro and outro")
