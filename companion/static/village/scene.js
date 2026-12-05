// PetScope Companion — the pet's village.
// A pop-up papercraft diorama seen from a relative top view: a round lane through a printed green, houses that rise one
// by one on their hinges, and the user's own pet — a little paper animal — walking the loop forever. The pet's coat
// colour comes from the page URL (?coat=%23rrggbb&species=cat|dog), so the companion app can hand it the REAL pet's
// colour from the stored profile. harness.js is the fixed kit; this file is the world.
//
// Built with the papercraft skill. The houses, trees and bushes reuse the shipped countryside kit (that kit is
// plumbing you may import); the ground, the round lane, the pop-up choreography and the walking pet are written here.

import * as P2 from 'papercraft/lib/paperkit-2d.js';
import { makeCard, crossCard } from 'papercraft/lib/paperkit-3d.js';
import * as EX from 'papercraft/examples/countryside.js';
import { boxHouse } from 'papercraft/examples/built-ground.js';
import { createLife } from 'papercraft/lib/paper-life.js';
import { createHarness } from './harness.js';

// ---- the pet, from the URL (the companion app fills these from the stored profile) --------------------------------
const Q = new URLSearchParams(location.search);
const SPECIES = Q.get('species') === 'dog' ? 'dog' : 'cat';
const COAT = /^#?[0-9a-fA-F]{6}$/.test(Q.get('coat') || '') ? (Q.get('coat').startsWith('#') ? Q.get('coat') : '#' + Q.get('coat'))
  : (SPECIES === 'dog' ? '#c98a4a' : '#e0882e');

// ---- 1. palette: a fresh spring-green village (the ground sits paler and greyer than the cards carry) --------------
const C = {
  ground: '#b7c178', wash: '#aec070', washWarm: '#c6cf8a', washCool: '#9fb57a',
  path: '#e9ddb6', pathWorn: '#f3ead0', pathEdge: '#94a556',
  leafA: '#6cae4a', leafB: '#4d8f3c', leafC: '#8ec257', pine: '#4a7f43', trunk: '#7a4a2a',
  wall: '#f0e3c3', roof: ['#c8513b', '#d98a3a', '#5f8aa8', '#9c6baa', '#c6473f', '#4f9d82'],
  window: '#ffc957', door: '#3f7a70', ink: '#2e2012', stone: '#b7a386', bush: '#3f8a74', bushB: '#7fa256',
};
const CX = 0, CZ = -6;              // the village green's centre
const RX = 19, RZ = 12.2;          // the lane's radii (an ellipse, seen a touch wider than deep from the top view)

const H = createHarness({
  ground: C.ground, stock: '#f4eeda',
  bounds: { x0: -42, x1: 42, z0: -34, z1: 18 },
  // a RELATIVE top view: pitched 54 deg down (the steep end of the papercraft lens), far enough to hold the whole ring
  view: Q.has('park') ? { pitch: 40, dist: 14, target: [CX, 1.8, CZ + 12.2] } : { pitch: 54, dist: 98, target: [CX, 1.0, CZ] },
  autoOpen: false,                 // nothing rises by itself: we raise the green, then the houses one by one
  play: false,
  // keep the whole village crisp: a wide focus band and a small max blur (barely any tilt-shift)
  lens: { maxBlur: 4, focusBand: 0.82, ramp: 0.4, nearGain: 1.0, farGain: 1.0 },
});
const THREE = H.THREE, D = P2.draw2;
const popup = (pts, paint, o = {}) => H.popup(pts, paint, o);

// ---- 2. the printed ground: green washes, then the round lane drawn by hand (a ribbon can't close a loop) ----------
const onLane = (x, z, half = 2.2) => {                      // distance test, for keeping pieces off the lane
  const dx = (x - CX) / RX, dz = (z - CZ) / RZ, r = Math.hypot(dx, dz);
  return Math.abs(r - 1) * Math.min(RX, RZ) < half;
};
H.printGround(({ g, ppu, X, Z, rnd, washes, drifts }) => {
  washes([C.wash, C.wash, C.washWarm, C.washCool, C.wash]);
  // the lane: a soft darker-green fringe, the pale torn-paper path on it, a worn lighter centre line
  const ring = (rx, rz, col, lw) => { g.save(); g.strokeStyle = col; g.lineWidth = lw * ppu; g.beginPath();
    g.ellipse(X(CX), Z(CZ), rx * ppu, rz * ppu, 0, 0, Math.PI * 2); g.stroke(); g.restore(); };
  ring(RX, RZ, P2.rgba(P2.shade(C.pathEdge, -0.05), 0.5), 5.4);     // green fringe under the path
  ring(RX, RZ, C.path, 4.2);                                        // the path paper
  ring(RX, RZ, P2.rgba(C.pathWorn, 0.6), 1.7);                      // worn centre
  // grit along the lane
  for (let k = 0, n = 520; k < n; k++) {
    const a = rnd() * 6.283, rr = 1 + (rnd() - 0.5) * 0.12;
    const x = CX + Math.cos(a) * RX * rr, z = CZ + Math.sin(a) * RZ * rr, r = (0.05 + rnd() * 0.06) * ppu;
    g.fillStyle = rnd() < 0.6 ? P2.rgba(P2.shade(C.path, -0.3), 0.5) : P2.rgba('#fff6e2', 0.7);
    g.beginPath(); g.ellipse(X(x), Z(z), r * 1.3, r, rnd() * 3, 0, 7); g.fill();
  }
  drifts((x, y) => {                                        // grass ticks + little flowers gathered in drifts
    if (rnd() < 0.78) { g.strokeStyle = P2.rgba(rnd() < 0.5 ? '#6c8046' : '#8ea658', 0.75); g.lineWidth = 1.5;
      g.beginPath(); g.moveTo(x, y); g.lineTo(x + (rnd() - 0.5) * 3, y - 5 - rnd() * 5); g.stroke(); }
    else { g.fillStyle = rnd() < 0.5 ? '#f3e6c8' : '#e7b7d0';
      for (let q = 0; q < 5; q++) { const t = q / 5 * 6.283; g.beginPath(); g.arc(x + Math.cos(t) * 2.1, y + Math.sin(t) * 2.1, 1.5, 0, 7); g.fill(); } }
  });
});

// ---- 3. the kit pieces (shipped countryside kit): trees, pines, bushes, flowers, a well ---------------------------
let rnd = P2.rng(77);
const between = (a, b) => a + rnd() * (b - a);
const mound = (w, h, lobes = 7, depth = 0.18) => P2.shape.mound(rnd, { w, h, lobes, depth });
const K = {
  tree: () => { const h = between(6.5, 8.5), w = h * between(0.76, 0.86);
    return [P2.roughen(EX.shape.tree(rnd, { w, h, lobes: 7 + Math.floor(rnd() * 3), canopy: 0.76, trunk: 0.26 }), rnd),
      EX.paintTree({ leaf: [C.leafA, C.leafB, C.leafC][Math.floor(rnd() * 3)], trunk: C.trunk, ink: C.ink }, { trunkTop: 0.24 })]; },
  pine: () => { const h = between(7, 9); return [P2.roughen(EX.shape.pine(rnd, { w: h * 0.6, h }), rnd), EX.paintPine({ leaf: C.pine, trunk: C.trunk, ink: C.ink })]; },
  shrub: () => { const w = between(3.6, 4.8); return [P2.roughen(mound(w, w * 0.62, 9, 0.12), rnd), EX.paintBush({ leaf: C.bush }, { bands: 2 })]; },
  flowers: () => [P2.roughen(mound(5.4, 1.9, 11, 0.25), rnd), EX.paintBush({ leaf: '#6f8f5a' }, { bands: 0, flowers: true, motifs: false })],
  tuft: () => [P2.shape.mound(rnd, { w: 3.2, h: 2.2, lobes: 7, depth: 0.42 }), EX.paintBush({ leaf: '#8f9c5c' }, { bands: 2, flowers: false, motifs: false })],
  rock: () => { const w = between(2.6, 3.8); return [P2.roughen(mound(w, w * 0.55, 4, 0.1), rnd), EX.paintRock({ stone: C.stone, ink: C.ink })]; },
  mushroom: () => [EX.props.mushroom(between(1.6, 2.1)), EX.paintMushroom()],
  bench: () => [EX.props.bench(1.9), EX.paintWood({ wood: '#a8683a' })],
  barrel: () => [EX.props.barrel(2.0), EX.paintWood({ wood: '#97552f' }, { planks: 4, vertical: true })],
  sign: () => [EX.props.signpost(3.0), EX.paintWood({ wood: '#b9844f' }, { planks: 1 })],
  fence: () => [EX.shape.fence({ w: 5.0, h: 1.8, pickets: 6 }), EX.paintWood({ wood: '#b07a48' }, { planks: 1 })],
  hen: () => EX.critter.hen(1.4),
};

// ---- 4. the hero: the pet as a slotted CROSS of the shipped critter art -------------------------------------------
// Two printed cat (or dog) cards slotted at 90 deg: from any side at least one plane shows the full, critic-tested
// silhouette (face, ears, tail), and the crossed plane gives it volume so it never goes knife-thin as it rounds the
// loop. The art faces +x (nose forward); the group yaws so +x points the way it travels. "Walking" is a trot-bob and a
// little lean — from the top view that reads as a pet trotting, without a fragile articulated-leg rig. Coat colour is
// the real pet's, passed in from the profile.
// a dog, drawn in the shipped critter style (the kit ships a cat and a fox but no dog): a sitting pup facing +x, with
// a round muzzle, a floppy ear, a collar and a short wagging-up tail. Returns [pts, paint] like the kit's critters.
function dogArt(h = 2.4, c = {}) {
  const coat = c.coat || '#c98a4a', pale = c.pale || P2.mix(coat, '#fff6e6', 0.62), dark = P2.shade(coat, -0.4), ink = '#2a1608', s = h;
  return P2.drawnPiece((g, k) => {
    g.fillStyle = k(coat);
    D.ell(g, -0.42 * s, 0.5 * s, 0.1 * s, 0.26 * s, 0.7);                 // tail (behind, curling up)
    D.ell(g, -0.12 * s, 0.32 * s, 0.33 * s, 0.32 * s);                   // haunch (sitting)
    D.ell(g, 0.18 * s, 0.46 * s, 0.24 * s, 0.4 * s);                     // back rising to the neck
    D.rect(g, 0.2 * s, 0, 0.16 * s, 0.5 * s, 0.07 * s);                  // front legs to the ground
    D.ell(g, 0.28 * s, 0.08 * s, 0.17 * s, 0.09 * s);                    // front paws
    D.ell(g, 0.36 * s, 0.86 * s, 0.21 * s, 0.2 * s);                     // head (up front)
    D.poly(g, [[0.48 * s, 0.94 * s], [0.5 * s, 1.14 * s], [0.34 * s, 1.0 * s]]);  // perky top of head
    D.ell(g, 0.58 * s, 0.76 * s, 0.17 * s, 0.12 * s);                    // snout forward + down
    g.fillStyle = k(dark); D.ell(g, 0.26 * s, 0.76 * s, 0.11 * s, 0.26 * s, 0.12);  // floppy ear down the side
    g.fillStyle = k(pale); D.ell(g, 0.24 * s, 0.28 * s, 0.12 * s, 0.26 * s);        // chest blaze (tall, narrow)
    D.ell(g, 0.62 * s, 0.72 * s, 0.1 * s, 0.08 * s);                     // pale muzzle
    g.fillStyle = k(dark, 'print'); D.ell(g, -0.16 * s, 0.46 * s, 0.14 * s, 0.16 * s);  // a back patch
    g.fillStyle = k('#c8513b', 'print'); D.rect(g, 0.2 * s, 0.58 * s, 0.22 * s, 0.05 * s, 0.025 * s); // collar
    g.fillStyle = k('#e8c25a', 'print'); D.ell(g, 0.32 * s, 0.57 * s, 0.03 * s, 0.03 * s);            // collar tag
    g.fillStyle = k(ink, 'print'); D.ell(g, 0.44 * s, 0.9 * s, 0.03 * s, 0.038 * s);  // eye
    D.ell(g, 0.73 * s, 0.76 * s, 0.038 * s, 0.034 * s);                  // nose
  }, { w: 1.9 * h, h: 1.4 * h, name: 'dog' });
}

function makePet(species, coat) {
  const art = species === 'dog' ? dogArt(2.6, { coat }) : EX.critter.cat(2.6, { coat });
  const node = crossCard(art[0], { paint: art[1], paper: H.paper, thickness: 0.08, edgeWidth: 0.06, pxPerUnit: 80, seed: 401, back: 'mirror', angle: 90, main: 'full' });
  const g = new THREE.Group(); g.add(node);
  const stepLen = 2.0;
  g.userData.stride = (walked, gait) => {
    const ph = walked / stepLen * Math.PI;
    g.position.y = Math.abs(Math.sin(ph)) * 0.14 * gait;        // the hop of a trot
    node.rotation.x = Math.sin(ph * 2) * 0.05 * gait;           // a gentle fore/aft rock
    node.rotation.z = Math.sin(ph) * 0.05 * gait;               // a little waddle
  };
  return g;
}

// ---- 5. build the world: the green, the houses around the lane, the dressing, the pet --------------------------------
const toRaise = [];                 // pieces raised in the opening wave
const houses = [];                  // raised one by one
const LIFE = { chimneys: [], flowers: [] };

// the pet: added straight to the scene (always present) and driven along the lane each step
const pet = makePet(SPECIES, COAT); pet.scale.setScalar(1.45); H.scene.add(pet);

// houses: spaced around the lane, OUTSIDE the ring, each turned to face the green
const N_HOUSES = 6;
for (let i = 0; i < N_HOUSES; i++) {
  const a = -Math.PI / 2 + i / N_HOUSES * Math.PI * 2 + 0.15;
  const hx = CX + Math.cos(a) * RX * 1.52, hz = CZ + Math.sin(a) * RZ * 1.62;
  const roof = C.roof[i % C.roof.length];
  const dims = { w: between(4.4, 5.2), d: between(3.6, 4.2), wallH: between(3.2, 3.8), roofH: between(2.3, 2.8), windows: 2 };
  const node = boxHouse({ ...dims, colors: { wall: C.wall, roof, window: C.window, door: C.door, ink: C.ink }, paper: H.paper, seed: 71 + i * 7, print: H.cardOpts(hx, hz) });
  const yaw = Math.atan2(CX - hx, CZ - hz);            // front toward the green
  const h = popup(null, null, { node, height: dims.wallH + dims.roofH, x: hx, z: hz, yaw, solid: dims.w * 0.42 });
  H.glowing(h.group);
  if (node.userData.chimneyTop) LIFE.chimneys.push(node.userData.chimneyTop);
  houses.push(h);
  // trees / pines behind each house, outside the ring
  const tx = CX + Math.cos(a) * RX * 1.9, tz = CZ + Math.sin(a) * RZ * 2.0;
  toRaise.push(popup(...(i % 2 ? K.pine() : K.tree()), { x: tx, z: tz, cross: true, sway: 0.7 }));
  // a little door scene between the house and the lane: a home reads as lived in (2-3 pieces, varied)
  const dx = CX + Math.cos(a) * RX * 1.28, dz = CZ + Math.sin(a) * RZ * 1.3;
  const DOOR = [['flowers', 'barrel'], ['bench', 'flowers'], ['barrel', 'hen'], ['flowers', 'mushroom'], ['bench', 'hen'], ['barrel', 'flowers']][i % 6];
  DOOR.forEach((kind, j) => {
    const ox = dx + (j - 0.5) * 2.6 * Math.cos(a + 1.3), oz = dz + (j - 0.5) * 2.6 * Math.sin(a + 1.3);
    if (onLane(ox, oz, 2.4)) return;
    toRaise.push(popup(...K[kind](), { x: ox, z: oz, scale: 0.8, sway: kind === 'flowers' ? 0.6 : 0, yaw: kind === 'hen' ? a + 2 : undefined }));
    if (kind === 'flowers') LIFE.flowers.push([ox, oz]);
  });
}

// the village green in the middle: a big tree, a signpost, benches, flower beds, bushes and a couple of hens
toRaise.push(popup(...K.tree(), { x: CX - 3, z: CZ - 0.5, cross: true, scale: 1.15, sway: 0.7 }));
toRaise.push(popup(...K.sign(), { x: CX + 1.5, z: CZ - 3.5, yaw: -0.3 }));
for (const [dx, dz, kind, sc] of [
  [4.5, -1.5, 'bench', 1], [-5.5, -3, 'shrub', 0.95], [2.8, 3.2, 'flowers', 1], [-3.5, 3.6, 'flowers', 0.95],
  [6, 2, 'tuft', 1], [-1.5, -4.2, 'flowers', 0.9], [5.5, -4, 'shrub', 0.85], [-6, 2.5, 'bench', 0.95],
  [0.5, 4.2, 'hen', 1], [-2.5, 1.5, 'hen', 1], [3.5, -3.5, 'mushroom', 0.9],
]) {
  const x = CX + dx, z = CZ + dz;
  if (onLane(x, z, 2.2)) continue;
  toRaise.push(popup(...K[kind](), { x, z, sway: ['flowers', 'shrub', 'tuft'].includes(kind) ? 0.6 : 0, scale: sc, yaw: kind === 'hen' ? (rnd() - 0.5) * 3 : undefined }));
  if (kind === 'flowers') LIFE.flowers.push([x, z]);
}
// a dense, varied scatter OUTSIDE the ring to fill the frame (trees, pines, bushes, rocks, mushrooms, tufts), off the lane
rnd = P2.rng(303);
const OUT = ['tree', 'tree', 'pine', 'shrub', 'rock', 'tuft', 'mushroom', 'flowers', 'barrel'];
for (let gx = -40; gx <= 40; gx += 4.6) for (let gz = -32; gz <= 15; gz += 4.6) {
  const x = gx + (rnd() - 0.5) * 2.6, z = gz + (rnd() - 0.5) * 2.6;
  const ex = (x - CX) / RX, ez = (z - CZ) / RZ, r = Math.hypot(ex, ez);
  if (r < 1.38 || onLane(x, z, 2.6)) continue;         // only outside the ring
  if (!H.inFrame(x, z, 0.08, 4)) continue;
  if (houses.some((h) => Math.hypot(x - h.x, z - h.z) < 4.2)) continue;
  if (toRaise.some((h) => Math.hypot(x - h.x, z - h.z) < 2.8)) continue;   // breathing room
  const kind = OUT[Math.floor(rnd() * OUT.length)];
  const big = kind === 'tree' || kind === 'pine';
  toRaise.push(popup(...K[kind](), { x, z, cross: big, sway: big || ['shrub', 'tuft', 'flowers'].includes(kind) ? 0.6 : 0, scale: big ? 1 : 0.75 + rnd() * 0.3 }));
}

// lamps at a few points along the lane (a warm pool for dusk/night)
for (let i = 0; i < 3; i++) { const a = i / 3 * Math.PI * 2;
  H.lamp(CX + Math.cos(a) * RX * 1.15, 3.2, CZ + Math.sin(a) * RZ * 1.15, 0.7, 9); }

// ---- 6. a living world: butterflies at the flowers, birds crossing, cloud shadows, chimney smoke -----------------
const life = createLife({ scene: H.scene, camera: H.camera, heroHeight: H.heroHeight, seed: 41, wind: [0.9, 0.3] });
life.flyers({ count: 7, colors: ['#fff6e0', '#f6c64a', '#ef8a3c', '#e79ec0'], anchors: LIFE.flowers, roam: 1.4 });
life.flock({ size: 5, height: 3.6, colors: ['#f6f1e6', '#e9e2d4'] });
life.cloudShadows({ count: 4 });
life.puffs({ at: LIFE.chimneys, perEmitter: 3, life: 4.5, rise: 0.45, size: [0.2, 0.45], colors: ['#f3e8d2', '#ece0c8'] });
life.reset(H.target);

// ---- 7. choreography: the green rises, then the houses one by one; the pet walks the lane forever ----------------
H.cue(0.2, () => toRaise.forEach((h, k) => H.fold(h, true, k * 0.05)));
houses.forEach((h, k) => H.cue(1.6 + k * 1.15, () => H.fold(h, true)));

const LAP = 26;                    // seconds per lap
const PARK = Q.has('park');        // debug: freeze the pet at the front of the lane for inspection
window.__pet = pet;
let walked = 0; const prev = new THREE.Vector3();
let started = false;
H.onStep((t, dt) => {
  const u = PARK ? Math.PI / 2 : -Math.PI / 2 + (t / LAP) * Math.PI * 2;  // start at the front of the ring
  const x = CX + Math.cos(u) * RX, z = CZ + Math.sin(u) * RZ;
  pet.position.set(x, 0, z);
  const tx = -Math.sin(u) * RX, tz = Math.cos(u) * RZ;        // tangent (direction of travel)
  pet.rotation.y = Math.atan2(-tz, tx);                        // the art faces +x: point +x along the tangent
  if (started) walked += Math.hypot(x - prev.x, z - prev.z);
  prev.set(x, 0, z); started = true;
  pet.userData.stride(walked, 1);
  life.update(dt, H.target);
});
H.onRestart(() => { walked = 0; started = false; life.reset(H.target); });

H.start();
