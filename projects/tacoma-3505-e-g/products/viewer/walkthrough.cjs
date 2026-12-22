// Record the viewer's guided walkthrough frame by frame with a virtual clock: performance.now() is stepped once per
// frame, so slow software WebGL still gives an even frame rate and every run gives the same frames.
//   node walkthrough.cjs <deliverables/viewer> <out> --count [--fps 24]          print the number of frames
//   node walkthrough.cjs <deliverables/viewer> <out> [--from N] [--to M] [--fps 24]   frames N..M-1 -> <out>/frames
//   node walkthrough.cjs <deliverables/viewer> <out> --stills 14,52.5            stills at those seconds -> <out>
// The page is served from memory; three.js comes from node_modules (npm ci) instead of the CDN.
const { chromium } = require('playwright');
const path = require('path'), fs = require('fs');
const [dir, out] = process.argv.slice(2, 4);
const arg = (k, d) => { const i = process.argv.indexOf(k); return i > 0 ? process.argv[i + 1] : d; };
const FPS = +arg('--fps', 24), FROM = +arg('--from', 0), TO = +arg('--to', 1e9), STILLS = arg('--stills', '');
const three = path.resolve(path.dirname(require.resolve('three')), '..');  // node_modules/three (main is build/three.cjs)
const VW = STILLS ? [960, 540] : [1280, 720];
// tour length from the page's own tour block (the same code the page runs)
const block = fs.readFileSync(path.join(dir, 'index.html'), 'utf8').split('/*TOUR-BEGIN*/')[1].split('/*TOUR-END*/')[0];
const total = new Function('THREE', block + '; return buildTour((x, y, z) => new THREE.Vector3(x, y, z)).total;')(require('three'));

const count = Math.floor(total * FPS + 1e-6) + 1;
if (process.argv.includes('--count')) { console.log(count); process.exit(0); }

(async () => {
  const b = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
  const ctx = await b.newContext({ viewport: { width: VW[0], height: VW[1] }, deviceScaleFactor: 1, colorScheme: 'light' });
  const p = await ctx.newPage(), errs = [];
  p.on('pageerror', e => errs.push(e.message));
  await p.addInitScript(() => { const n = performance.now.bind(performance); window.__vt = null; performance.now = () => (window.__vt ?? n()); });
  await p.route('**/*', r => {
    const u = r.request().url();
    if (u.startsWith('https://cdn.jsdelivr.net/npm/three@0.147.0/'))
      return r.fulfill({ path: path.join(three, u.split('three@0.147.0/')[1]), contentType: 'application/javascript' });
    if (u.startsWith('http://viewer.local/')) {
      const f = u.slice('http://viewer.local/'.length) || 'index.html';
      return r.fulfill({ path: path.join(dir, f), contentType: f.endsWith('.json') ? 'application/json' : 'text/html' });
    }
    return r.abort();  // web fonts: the page falls back to system fonts
  });
  await p.goto('http://viewer.local/index.html');
  await p.waitForSelector('#load', { state: 'detached', timeout: 120000 });
  // full-window stage, no buttons; the caption, progress bar and "illustrative" tag stay
  await p.addStyleTag({ content: '#stage{position:fixed!important;inset:0!important;height:auto!important;z-index:5}#tour .ctl{display:none!important}' });
  await p.evaluate(() => { window.__vt = 0; document.querySelector('#v-walk').click(); });
  const raf = () => p.evaluate(() => new Promise(r => requestAnimationFrame(() => r())));  // the page's frame runs first
  const advance = async dt => { await p.evaluate(d => { window.__vt += d * 1000; }, dt); await raf(); };
  await raf();
  let t = 0;
  const seek = async t1 => { while (t < t1 - 1e-9) { const d = Math.min(0.1, t1 - t); t += d; await advance(d); } t = t1; };  // the page clamps dt at 0.1 s
  if (STILLS) {
    fs.mkdirSync(out, { recursive: true });
    for (const [i, s] of STILLS.split(',').map(Number).entries()) {
      await seek(s);
      await p.screenshot({ path: path.join(out, `still-${String(i).padStart(2, '0')}.png`) });
    }
  } else {
    fs.mkdirSync(path.join(out, 'frames'), { recursive: true });
    await seek(FROM / FPS);
    for (let f = FROM; f < Math.min(TO, count); f++) {
      await p.screenshot({ path: path.join(out, 'frames', `f${String(f).padStart(5, '0')}.png`) });
      t = (f + 1) / FPS;
      await advance(1 / FPS);
    }
  }
  if (errs.length) { console.error('page errors:', errs); process.exitCode = 1; }
  await b.close();
})().catch(e => { console.error(e); process.exit(1); });
