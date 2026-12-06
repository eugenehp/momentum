// Headless check of the twin for scripts/validate.py --twin: serves twin/web statically on a free port,
// opens Potsdam in Chrome, and in Today and in Redesign 2031 switches on each worst case (river flood
// 1-in-500, wildfire) and the heat, one at a time. Fails on any page error, on a worst case that reaches no
// building, on a flood with no water or a fire that does not start, and on a 2031 project the overlay
// does not draw (pumps, substations, sprinklers, towers and firefighting water, fountains).
//
//   node scripts/twin_check.cjs        (needs python3, puppeteer-core and a local Chrome;
//                                       PUPPETEER=/path/to/puppeteer-core, CHROME=/path/to/chrome)
const { spawn } = require('child_process');
const net = require('net');
const path = require('path');
const puppeteer = require(process.env.PUPPETEER || '/Users/Shared/threers/web/node_modules/puppeteer-core');

const WEB = path.resolve(__dirname, '../twin/web');
const wait = ms => new Promise(r => setTimeout(r, ms));
const freePort = () => new Promise(r => { const s = net.createServer().listen(0, () => { const p = s.address().port; s.close(() => r(p)); }); });

(async () => {
  const port = await freePort();
  const srv = spawn('python3', ['-m', 'http.server', String(port), '--bind', '127.0.0.1'], { cwd: WEB, stdio: 'ignore' });
  const fails = [], errors = [];
  const fail = m => { fails.push(m); console.log('FAIL', m); };
  let b;
  try {
    for (let i = 0; i < 60; i++) { try { if ((await fetch(`http://127.0.0.1:${port}/`)).ok) break; } catch { } await wait(500); }
    b = await puppeteer.launch({ executablePath: process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new',
      args: ['--enable-unsafe-webgpu', '--enable-features=Vulkan,WebGPU', '--ignore-gpu-blocklist', '--enable-gpu', '--use-angle=metal', '--window-size=1440,900'] });
    const p = await b.newPage(); await p.setViewport({ width: 1440, height: 900 });
    p.on('pageerror', e => errors.push(e.message));
    p.on('response', r => { if (r.status() >= 400 && !r.url().includes('/api/') && !r.url().includes('favicon')) errors.push(`${r.status()} ${r.url()}`); });
    await p.goto(`http://127.0.0.1:${port}/?city=potsdam`, { waitUntil: 'load' });
    await p.waitForFunction(() => window.__city && window.__city.ready, { timeout: 300000, polling: 500 });
    await wait(3000);
    const only = s => p.evaluate(s => {
      document.querySelectorAll('.hz-toggle[aria-pressed=true]').forEach(e => e.click());
      document.querySelector(`.hz-toggle[data-s=${s}]`)?.click();
    }, s);
    const year = y => p.evaluate(y => [...document.querySelectorAll('button')].find(e => e.textContent.trim() === y)?.click(), y);
    const read = () => p.evaluate(() => {
      const row = [...document.querySelectorAll('.hz-row.on .hz-stats b')].map(e => +e.textContent.replace(/,/g, ''));
      const n = c => document.querySelectorAll(`#overlay .${c}`).length;
      return { buildings: row[0], flood: window.__city.flood?.wet || 0, fire: window.__city.fire?.burnt + window.__city.fire?.burning || 0,
               pump: n('pump'), sub: n('sub'), spr: n('spr'), tower: n('tower'), fw: n('fw'), fount: n('fount') };
    });
    for (const y of ['Today', 'Redesign 2031']) {
      await year(y); await wait(2500);
      const design = y !== 'Today';
      for (const s of ['flood500', 'wildfire', 'heat']) {
        await only(s); await wait(s === 'heat' ? 3000 : 12000);
        const r = await read();
        console.log(y, s, JSON.stringify(r));
        if (s === 'flood500') {
          if (!r.flood) fail(`${y}: the 1-in-500 flood shows no water`);
          if (!r.sub) fail(`${y}: no substations drawn in the flood`);
          if (design && !r.pump) fail(`${y}: no pumping stations drawn`);
          if (!design && !(r.buildings > 0)) fail(`${y}: the 1-in-500 flood reaches no building`);
        }
        if (s === 'wildfire') {
          if (!r.fire) fail(`${y}: the wildfire does not start`);
          if (!(r.buildings > 0)) fail(`${y}: the wildfire reaches no building`);
          if (design && !(r.spr && r.tower && r.fw)) fail(`${y}: sprinklers, towers or firefighting water not drawn`);
        }
        if (s === 'heat' && design && !r.fount) fail(`${y}: no fountains drawn in the heat`);
      }
    }
    for (const e of errors) fail(`page: ${e}`);
  } catch (e) {
    fail(String(e && e.stack || e));
  } finally {
    await b?.close();
    srv.kill();
  }
  console.log(fails.length ? `${fails.length} failed` : 'twin: every worst case switches on in Today and Redesign 2031, no errors');
  process.exit(fails.length ? 1 : 0);
})();
