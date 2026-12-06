// "Play simulation": the scenarios one after another, with the camera flown to where each one
// matters (hazards.js starts it from the panel; app.js gives it flyTo). Before each step a title card
// says, in large type in the middle of the screen, what is shown (the scored data) and what is
// simulated (the water and fire that move). Every step is the same action a person could take in the
// panel, so the readout and the legend stay true while it plays.

const STEPS = [
  { title: 'Potsdam today', shown: '53,634 buildings, 203,777 residents, on real terrain',
    sim: 'Nothing yet: this is the city as it stands',
    view: { x: -600, z: -200, distance: 7500, azimuth: 10, elevation: 55 }, fly: 4, set: [], hold: 1 },
  { title: 'River flood · 1 in 10 years', shown: 'Buildings the river reaches about once a decade (JRC flood depths)',
    sim: 'Water rising out of the Havel and flowing over the ground',
    view: { x: -600, z: -200, distance: 4800, azimuth: 15, elevation: 50 }, fly: 3, set: ['flood10'], hold: 4 },
  { title: 'River flood · 1 in 100 years', shown: 'A rarer, higher flood: more buildings, deeper water',
    sim: 'The water spreading further, to the 1-in-100 extent',
    set: ['flood100'], hold: 5 },
  { title: 'River flood · 1 in 500 years', shown: 'The worst case the judges score: 32,484 residents in the zone (PangeAI check_city)',
    sim: 'The water reaching its worst-case extent and depth',
    set: ['flood500'], view: { azimuth: 30 }, fly: 4, hold: 3 },
  { title: 'Wildfire', shown: 'Homes where the city meets forest and grassland (the scored WUI zone)',
    sim: 'Fires starting in the forests and spreading with fuel, slope and wind',
    set: ['wildfire'], view: { x: -1500, z: -1500, distance: 14000, azimuth: 10, elevation: 58 }, fly: 4, hold: 6 },
  { title: 'Summer heat', shown: 'Hot spots: sealed ground with no shade or water nearby',
    sim: 'Nothing moves: heat is a proxy from land cover, not a simulation',
    set: ['heat'], view: { x: -900, z: -700, distance: 2600, azimuth: 35, elevation: 42 }, fly: 4, hold: 1.5 },
  { title: 'All three at once', shown: 'How many hazards reach each building in the worst case',
    sim: 'Worst-case flood water and the spreading fire together',
    multi: true, view: { x: -900, z: -700, distance: 8000, elevation: 55, azimuth: 30 }, fly: 4, hold: 4 },
  // the redesign: the same Earth, a different city
  { title: 'Redesign 2031', shown: '{moved} people move out of harm\'s way into {quarters} new quarters on safe farmland near rail',
    sim: 'Homes on the flood plain and among forest come down; the new quarters rise; the land turns green',
    design: true, set: [], view: { x: -2500, z: -6500, distance: 15000, azimuth: 5, elevation: 55 }, fly: 4, hold: 5 },
  { title: 'River flood · 1 in 500 years, again', shown: 'The same worst-case flood on the redesigned city',
    sim: 'The same water: it now reaches wetland and parks, not homes',
    design: true, set: ['flood500'], view: { x: -600, z: -200, distance: 4800, azimuth: 20, elevation: 50 }, fly: 4, hold: 5 },
  { title: 'Wildfire, again', shown: 'The same fires on the redesigned city',
    sim: 'Fires spreading from the forests as before; fewer homes stand in their way',
    design: true, set: ['wildfire'], view: { x: -1500, z: -1500, distance: 14000, azimuth: 10, elevation: 58 }, fly: 4, hold: 6 },
];

const CARD_S = 2.6;   // seconds a title card stays up (it fades in and out within this)

export function card() {
  let el = document.getElementById('stage-card');
  if (!el) {
    el = document.createElement('div');
    el.id = 'stage-card';
    el.className = 'stage-card';
    el.setAttribute('aria-live', 'polite');
    document.body.append(el);
  }
  return el;
}

/**
 * Play the steps. `hz` is the Hazards instance, `flyTo(view, seconds)` the camera flight,
 * `apply()` recolours and redraws the panel. Resolves when done or stopped (`signal.aborted`).
 */
export async function playTour({ hz, flyTo, apply, onStep, signal }) {
  const wait = s => new Promise(r => setTimeout(r, s * 1000));
  const el = card();
  try {
    for (const [i, st] of STEPS.entries()) {
      if (signal.aborted) return;
      const D = hz.meta?.design || {}, fill = t => t.replace('{moved}', (D.moved ?? 0).toLocaleString('en-US')).replace('{quarters}', D.quarters ?? '');
      el.innerHTML = `<div class="stage-step">${i + 1} / ${STEPS.length}</div>
        <h2>${st.title}</h2>
        <p><b>Shown</b>${fill(st.shown)}</p>
        <p><b>Simulated</b>${fill(st.sim)}</p>`;
      el.classList.add('on');
      // the scenario starts under the card, so the water or fire is already moving when it lifts
      hz.setDesign?.(!!st.design);
      hz.multi = !!st.multi;
      if (st.set) hz.active = new Set(st.set);
      onStep?.(i, STEPS.length, st.title);
      apply();
      await wait(CARD_S);
      el.classList.remove('on');
      if (signal.aborted) return;
      if (st.view) await flyTo(st.view, st.fly || 3);
      if (signal.aborted) return;
      await wait(st.hold ?? 2);
    }
  } finally {
    el.classList.remove('on');
  }
}
