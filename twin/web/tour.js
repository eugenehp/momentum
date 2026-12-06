// "Play simulation": the scenarios one after another, with the camera flown to where each one
// matters (hazards.js starts it from the panel; app.js gives it flyTo). Every step is the same
// action a person could take in the panel, so the readout and the legend stay true while it plays.

const STEPS = [
  { say: 'Potsdam today: 53,634 buildings', view: { x: -600, z: -200, distance: 7500, azimuth: 10, elevation: 55 }, fly: 4, set: [], hold: 1.5 },
  { say: 'River flood, 1-in-10 years', view: { x: -600, z: -200, distance: 4800, azimuth: 15, elevation: 50 }, fly: 3, set: ['flood10'], hold: 3 },
  { say: 'River flood, 1-in-100 years', set: ['flood100'], hold: 3 },
  { say: 'River flood, 1-in-500 years: the worst case', set: ['flood500'], view: { azimuth: 30 }, fly: 4, hold: 1 },
  { say: 'Wildfire: where homes meet forest', set: ['wildfire'], view: { azimuth: 40 }, fly: 4, hold: 1 },
  { say: 'Summer heat: sealed ground, no shade', set: ['heat'], view: { x: -900, z: -700, distance: 2600, azimuth: 35, elevation: 42 }, fly: 4, hold: 1.5 },
  { say: 'All three at once', multi: true, view: { distance: 7000, elevation: 55, azimuth: 30 }, fly: 4, hold: 2 },
];

/**
 * Play the steps. `hz` is the Hazards instance, `flyTo(view, seconds)` the camera flight,
 * `apply()` recolours and redraws the panel. Resolves when done or stopped (`signal.aborted`).
 */
export async function playTour({ hz, flyTo, apply, onStep, signal }) {
  const wait = s => new Promise(r => setTimeout(r, s * 1000));
  for (const [i, st] of STEPS.entries()) {
    if (signal.aborted) return;
    hz.multi = !!st.multi;
    if (st.set) hz.active = new Set(st.set);
    onStep?.(i, STEPS.length, st.say);
    apply();
    if (st.view) await flyTo(st.view, st.fly || 3);
    if (signal.aborted) return;
    await wait(st.hold ?? 2);
  }
}
