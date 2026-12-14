// Walk the guided tour's camera path and test the eye against every interior and furniture box in model.json.
//   node route.cjs <deliverables/viewer> [clearance_in=5] [--json]
// Fails (exit 1) if the eye comes within the clearance of a wall, floor, stair or furniture box, or is ever less than
// 48 in above the surface below it. Model inches: x right, y toward the rear, z up. The shell is skipped (its wall
// boxes span the door and window openings), and so is the street (y < -285 in).
const fs = require('fs'), path = require('path');
const THREE = require('three');
const dir = process.argv[2], R = +(process.argv[3] || 5), MIN_EYE = 48, IN = 0.0254;
const html = fs.readFileSync(path.join(dir, 'index.html'), 'utf8');
const block = html.split('/*TOUR-BEGIN*/')[1].split('/*TOUR-END*/')[0];
const {buildTour, poseAt} = new Function('THREE', block + '; return {buildTour, poseAt};')(THREE);
const tour = buildTour((x, y, z) => new THREE.Vector3(x, y, z));

// boxes from the .glb: node translation + POSITION accessor bounds; glTF (x, y, z) = model (x, z, -y)
const m = JSON.parse(fs.readFileSync(path.join(dir, 'model.json'), 'utf8'));
const glb = Buffer.from(m.glb, 'base64'), g = JSON.parse(glb.subarray(20, 20 + glb.readUInt32LE(12)).toString());
const boxes = [];
for (const n of g.nodes) {
  if (n.mesh === undefined || (n.extras || {}).level === 'shell') continue;
  const a = g.accessors[g.meshes[n.mesh].primitives[0].attributes.POSITION], t = n.translation || [0, 0, 0];
  const lo = [0, 1, 2].map(i => t[i] + a.min[i]), hi = [0, 1, 2].map(i => t[i] + a.max[i]);
  boxes.push({id: n.name, trade: n.extras.trade, lo: [lo[0] / IN, -hi[2] / IN, lo[1] / IN], hi: [hi[0] / IN, -lo[2] / IN, hi[1] / IN]});
}

const hits = new Map();
let minEye = Infinity, at = null;
for (let t = 0; t <= tour.total; t += 0.02) {
  const q = poseAt(tour, t), p = q.pos;
  if (p.y < -285) continue;
  for (const b of boxes) {
    if (p.x > b.lo[0] - R && p.x < b.hi[0] + R && p.y > b.lo[1] - R && p.y < b.hi[1] + R && p.z > b.lo[2] - R && p.z < b.hi[2] + R) {
      const key = `${q.i} ${b.id}`;
      if (!hits.has(key)) hits.set(key, `t=${t.toFixed(2)} s, leg ${q.i}: eye (${p.x.toFixed(1)}, ${p.y.toFixed(1)}, ${p.z.toFixed(1)}) within ${R} in of ${b.trade} ${b.id}`);
    }
  }
  let below = -Infinity;
  for (const b of boxes) if (p.x > b.lo[0] && p.x < b.hi[0] && p.y > b.lo[1] && p.y < b.hi[1] && b.hi[2] <= p.z) below = Math.max(below, b.hi[2]);
  if (below > -Infinity && p.z - below < minEye) { minEye = p.z - below; at = t; }
}
const res = {tour_s: +tour.total.toFixed(2), legs: tour.legs.length, boxes: boxes.length, clearance_in: R,
  collisions: [...hits.values()], min_eye_above_surface_in: +minEye.toFixed(1), min_eye_at_s: +at.toFixed(2)};
const ok = !res.collisions.length && minEye >= MIN_EYE;
if (process.argv.includes('--json')) console.log(JSON.stringify({...res, ok}));
else {
  console.log(`tour ${res.tour_s} s, ${res.legs} legs, ${res.boxes} boxes, clearance ${R} in`);
  console.log(res.collisions.length ? res.collisions.join('\n') : 'no collisions');
  console.log(`lowest eye height above the surface below it: ${res.min_eye_above_surface_in} in (t=${res.min_eye_at_s} s; minimum ${MIN_EYE})`);
}
process.exit(ok ? 0 : 1);
