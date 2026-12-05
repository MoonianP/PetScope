/* PetScope Companion — upload flow + a procedural, trait-driven animated pet.
 *
 * Lineage note: the behaviour model (idle / walk / sit / sleep state machine,
 * click-to-pet with floating hearts) follows Cat-Pet. The renderer here is
 * new: it draws cats AND dogs on a 2D canvas, coloured by the traits the
 * likeness layer returns, instead of Cat-Pet's fixed orange pixel sprites.
 */
'use strict';

// ─────────────────────────────────────────────────────────────── helpers
const $ = (sel) => document.querySelector(sel);
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

function hexToRgb(h) {
  h = (h || '#b8946a').replace('#', '');
  return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
}
function shade(hex, amt) {         // amt<0 darker, amt>0 lighter
  const [r, g, b] = hexToRgb(hex);
  const f = (c) => clamp(Math.round(c + 255 * amt), 0, 255);
  return `rgb(${f(r)},${f(g)},${f(b)})`;
}

// ─────────────────────────────────────────────────────────── the Pet
class Pet {
  constructor(canvas, profile) {
    this.c = canvas;
    this.ctx = canvas.getContext('2d');
    this.setProfile(profile);

    this.W = canvas.width;
    this.H = canvas.height;
    this.ground = this.H - 54;

    this.x = this.W / 2;
    this.dir = 1;
    this.speed = 1.3;

    this.state = 'idle';
    this.t = 0;            // global time (frames)
    this.stateT = 0;       // time in current state
    this.nextAuto = 180;   // frames until next autonomous state change
    this.blink = 0;        // blink countdown
    this.hearts = [];

    this._raf = null;
    this.loop = this.loop.bind(this);
  }

  setProfile(p) {
    this.p = p;
    // Size by build.
    const build = p.build || 'medium';
    this.scale = build === 'stocky' ? 1.12 : build === 'slim' ? 0.9 : 1.0;
    this.bodyFat = build === 'stocky' ? 1.18 : build === 'slim' ? 0.82 : 1.0;
  }

  start() { if (!this._raf) this._raf = requestAnimationFrame(this.loop); }
  stop()  { if (this._raf) cancelAnimationFrame(this._raf); this._raf = null; }

  setState(s) { this.state = s; this.stateT = 0; }

  petMe() {
    for (let i = 0; i < 6; i++) {
      this.hearts.push({
        x: this.headScreenX() + (Math.random() - 0.5) * 50,
        y: this.ground - 150 * this.scale + (Math.random() - 0.5) * 20,
        vy: -0.6 - Math.random() * 0.6, life: 60 + Math.random() * 30, a: 1,
      });
    }
    if (this.state === 'sleep') this.setState('idle');
    this.happy = 40;
    chirp(this.p.species);
  }

  headScreenX() { return this.x + this.dir * 62 * this.scale; }

  // ───────────────────────────────── update
  update() {
    this.t++; this.stateT++;
    if (this.blink > 0) this.blink--;
    else if (Math.random() < 0.012) this.blink = 7;
    if (this.happy > 0) this.happy--;

    // Autonomous behaviour when idle-ish.
    if (this.state !== 'walk') {
      this.nextAuto--;
      if (this.nextAuto <= 0) {
        const pick = Math.random();
        this.setState(pick < 0.4 ? 'walk' : pick < 0.6 ? 'sit' : pick < 0.72 ? 'sleep' : 'idle');
        this.nextAuto = 160 + Math.random() * 260;
      }
    }

    if (this.state === 'walk') {
      this.x += this.dir * this.speed;
      const margin = 90 * this.scale;
      if (this.x > this.W - margin) { this.x = this.W - margin; this.dir = -1; }
      if (this.x < margin)          { this.x = margin;          this.dir = 1; }
      if (this.stateT > 150 + Math.random() * 120) { this.setState('idle'); this.nextAuto = 120; }
    }

    // hearts
    for (const h of this.hearts) { h.y += h.vy; h.life--; h.a = clamp(h.life / 40, 0, 1); }
    this.hearts = this.hearts.filter((h) => h.life > 0);
  }

  // ───────────────────────────────── draw
  loop() {
    this.update();
    const ctx = this.ctx;
    ctx.clearRect(0, 0, this.W, this.H);
    this.drawGround();
    this.drawPet();
    this.drawHearts();
    this._raf = requestAnimationFrame(this.loop);
  }

  drawGround() {
    const ctx = this.ctx;
    ctx.strokeStyle = 'rgba(255,255,255,0.10)';
    ctx.lineWidth = 2; ctx.setLineDash([7, 9]);
    ctx.beginPath(); ctx.moveTo(0, this.ground + 2); ctx.lineTo(this.W, this.ground + 2); ctx.stroke();
    ctx.setLineDash([]);
  }

  drawHearts() {
    const ctx = this.ctx;
    for (const h of this.hearts) {
      ctx.save(); ctx.globalAlpha = h.a; ctx.font = '20px serif';
      ctx.fillText('💛', h.x, h.y); ctx.restore();
    }
  }

  drawPet() {
    const ctx = this.ctx;
    const p = this.p;
    const s = this.scale;

    ctx.save();
    ctx.translate(this.x, this.ground);
    ctx.scale(this.dir, 1);   // canonical: face +x

    // state geometry
    const breathe = Math.sin(this.t * 0.06) * 2;
    const sleeping = this.state === 'sleep';
    const sitting = this.state === 'sit';
    const walking = this.state === 'walk';
    const legSwing = walking ? Math.sin(this.t * 0.35) : 0;

    // shadow
    ctx.save();
    ctx.scale(1, 0.32);
    ctx.fillStyle = 'rgba(0,0,0,0.35)';
    ctx.beginPath(); ctx.ellipse(0, 6, 90 * s, 42 * s, 0, 0, Math.PI * 2); ctx.fill();
    ctx.restore();

    if (sleeping) { this.drawSleeping(ctx, s); ctx.restore(); return; }

    const hipDrop = sitting ? 26 * s : 0;         // sit lowers the rear
    const bodyY = -92 * s + breathe + (sitting ? 10 * s : 0);
    const bodyW = 78 * s;
    const bodyH = 46 * s * this.bodyFat;

    // ── legs (behind body) ──
    this.drawLegs(ctx, s, legSwing, hipDrop, sitting);

    // ── tail ──
    this.drawTail(ctx, s, bodyY);

    // ── body ──
    ctx.fillStyle = p.primary_color;
    roundedBlob(ctx, -bodyW, bodyY - bodyH, bodyW * 2, bodyH * 2 + hipDrop, 34 * s);
    ctx.fill();

    this.applyBodyPattern(ctx, s, bodyY, bodyW, bodyH, hipDrop);

    // ── head ──
    this.drawHead(ctx, s, bodyY, bodyW);

    ctx.restore();
  }

  drawLegs(ctx, s, swing, hipDrop, sitting) {
    const p = this.p;
    const legColor = (p.pattern === 'pointed' && p.secondary_color) ? p.secondary_color
                    : (p.pattern === 'tuxedo' && p.secondary_color) ? p.secondary_color
                    : shade(p.primary_color, -0.06);
    const legW = 15 * s, legH = 50 * s;
    const foot = this.ground ? 0 : 0;
    const drawLeg = (lx, phase, isBack) => {
      const lift = sitting && isBack ? -legH * 0.5 : Math.max(0, Math.sin(phase) * 10 * s);
      ctx.fillStyle = legColor;
      roundedRect(ctx, lx - legW / 2, -legH - (sitting && isBack ? -hipDrop : 0), legW, legH - lift, 7 * s);
      ctx.fill();
    };
    // back pair then front pair (swing opposite phases)
    drawLeg(-48 * s, this.t * 0.35 + Math.PI, true);
    drawLeg(-30 * s, this.t * 0.35, true);
    drawLeg(40 * s, this.t * 0.35, false);
    drawLeg(56 * s, this.t * 0.35 + Math.PI, false);
    void foot; void swing;
  }

  drawTail(ctx, s, bodyY) {
    const p = this.p;
    const wag = Math.sin(this.t * (this.happy > 0 ? 0.4 : 0.1)) * (this.happy > 0 ? 18 : 9) * s;
    const tipPointed = p.pattern === 'pointed' && p.secondary_color;
    ctx.strokeStyle = tipPointed ? p.secondary_color : shade(p.primary_color, -0.04);
    ctx.lineWidth = (p.species === 'dog' ? 15 : 11) * s;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.moveTo(-70 * s, bodyY + 6 * s);
    ctx.quadraticCurveTo(-110 * s, bodyY - 18 * s + wag, -96 * s, bodyY - 56 * s + wag);
    ctx.stroke();
  }

  drawHead(ctx, s, bodyY, bodyW) {
    const p = this.p;
    const hx = bodyW + 20 * s;
    const hy = bodyY - 34 * s;
    const hr = 38 * s;

    // ears
    const earColor = (p.pattern === 'pointed' && p.secondary_color) ? p.secondary_color
                    : shade(p.primary_color, -0.05);
    ctx.fillStyle = earColor;
    if (p.species === 'cat') {
      triangle(ctx, hx - 20 * s, hy - hr + 6 * s, hx - 2 * s, hy - hr - 26 * s, hx + 10 * s, hy - hr + 8 * s); ctx.fill();
      triangle(ctx, hx + 14 * s, hy - hr + 6 * s, hx + 30 * s, hy - hr - 22 * s, hx + 40 * s, hy - hr + 12 * s); ctx.fill();
    } else {
      ctx.beginPath(); ctx.ellipse(hx - 22 * s, hy - 6 * s, 12 * s, 26 * s, 0.5, 0, Math.PI * 2); ctx.fill();
      ctx.beginPath(); ctx.ellipse(hx + 30 * s, hy - 6 * s, 12 * s, 26 * s, -0.5, 0, Math.PI * 2); ctx.fill();
    }

    // head
    ctx.fillStyle = p.primary_color;
    ctx.beginPath(); ctx.arc(hx, hy, hr, 0, Math.PI * 2); ctx.fill();

    // face markings for pointed / tuxedo
    if (p.secondary_color && (p.pattern === 'pointed' || p.pattern === 'tuxedo')) {
      ctx.save(); ctx.beginPath(); ctx.arc(hx, hy, hr, 0, Math.PI * 2); ctx.clip();
      ctx.fillStyle = p.secondary_color;
      ctx.beginPath();
      ctx.ellipse(hx + 16 * s, hy + 8 * s, 22 * s, 20 * s, 0, 0, Math.PI * 2); ctx.fill();
      ctx.restore();
    }

    // muzzle
    ctx.fillStyle = shade(p.primary_color, 0.16);
    ctx.beginPath(); ctx.ellipse(hx + 24 * s, hy + 10 * s, 14 * s, 11 * s, 0, 0, Math.PI * 2); ctx.fill();

    // nose
    ctx.fillStyle = '#2a2024';
    ctx.beginPath(); ctx.ellipse(hx + 34 * s, hy + 6 * s, 4.5 * s, 3.5 * s, 0, 0, Math.PI * 2); ctx.fill();

    // eye (near side) with blink
    const eyeX = hx + 14 * s, eyeY = hy - 4 * s;
    if (this.blink > 0) {
      ctx.strokeStyle = '#2a2024'; ctx.lineWidth = 2.5 * s;
      ctx.beginPath(); ctx.moveTo(eyeX - 7 * s, eyeY); ctx.lineTo(eyeX + 7 * s, eyeY); ctx.stroke();
    } else {
      ctx.fillStyle = '#ffffff';
      ctx.beginPath(); ctx.ellipse(eyeX, eyeY, 8 * s, 9 * s, 0, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = p.eye_color || '#8bba5a';
      ctx.beginPath(); ctx.arc(eyeX + 1.5 * s, eyeY, 5 * s, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#17110f';
      ctx.beginPath(); ctx.arc(eyeX + 2 * s, eyeY, 2.4 * s, 0, Math.PI * 2); ctx.fill();
    }

    // cat whiskers
    if (p.species === 'cat') {
      ctx.strokeStyle = 'rgba(255,255,255,0.5)'; ctx.lineWidth = 1.2 * s;
      for (const dy of [-3, 3]) {
        ctx.beginPath(); ctx.moveTo(hx + 30 * s, hy + 8 * s + dy * s);
        ctx.lineTo(hx + 54 * s, hy + 6 * s + dy * 3 * s); ctx.stroke();
      }
    }
  }

  applyBodyPattern(ctx, s, bodyY, bodyW, bodyH, hipDrop) {
    const p = this.p;
    if (p.pattern === 'solid' || !p.secondary_color) return;
    ctx.save();
    roundedBlob(ctx, -bodyW, bodyY - bodyH, bodyW * 2, bodyH * 2 + hipDrop, 34 * s);
    ctx.clip();
    ctx.fillStyle = p.secondary_color;

    if (p.pattern === 'tabby') {
      ctx.globalAlpha = 0.8;
      for (let i = -bodyW + 12 * s; i < bodyW; i += 20 * s) {
        roundedRect(ctx, i, bodyY - bodyH, 7 * s, bodyH * 2 + hipDrop, 3 * s); ctx.fill();
      }
    } else if (p.pattern === 'spotted') {
      for (let i = 0; i < 8; i++) {
        const sx = -bodyW + Math.random() * bodyW * 2;
        const sy = bodyY - bodyH + Math.random() * bodyH * 2;
        ctx.beginPath(); ctx.arc(sx, sy, 6 * s, 0, Math.PI * 2); ctx.fill();
      }
    } else if (p.pattern === 'tuxedo') {
      ctx.beginPath(); ctx.ellipse(bodyW * 0.45, bodyY + 10 * s, 28 * s, 30 * s, 0, 0, Math.PI * 2); ctx.fill();
    } else { // bicolor / patched — keep patches low & asymmetric so they read
             // as chest/back markings, not eyes on the torso
      ctx.beginPath(); ctx.ellipse(bodyW * 0.28, bodyY + bodyH * 0.5, 30 * s, 26 * s, 0, 0, Math.PI * 2); ctx.fill();
      ctx.beginPath(); ctx.ellipse(-bodyW * 0.5, bodyY + bodyH * 0.2, 22 * s, 18 * s, 0, 0, Math.PI * 2); ctx.fill();
    }
    ctx.restore();
  }

  drawSleeping(ctx, s) {
    const p = this.p;
    const breathe = Math.sin(this.t * 0.05) * 2;
    // lying blob
    ctx.fillStyle = p.primary_color;
    ctx.beginPath();
    ctx.ellipse(0, -28 * s + breathe, 92 * s, 30 * s * this.bodyFat, 0, 0, Math.PI * 2); ctx.fill();
    // curled head
    ctx.beginPath(); ctx.arc(-66 * s, -34 * s + breathe, 30 * s, 0, Math.PI * 2); ctx.fill();
    // ear
    ctx.fillStyle = shade(p.primary_color, -0.05);
    if (p.species === 'cat') { triangle(ctx, -78 * s, -58 * s, -66 * s, -82 * s, -52 * s, -58 * s); ctx.fill(); }
    else { ctx.beginPath(); ctx.ellipse(-82 * s, -44 * s, 9 * s, 18 * s, 0.4, 0, Math.PI * 2); ctx.fill(); }
    // closed eye
    ctx.strokeStyle = '#2a2024'; ctx.lineWidth = 2.4 * s;
    ctx.beginPath(); ctx.arc(-56 * s, -36 * s + breathe, 6 * s, 0.2, Math.PI - 0.2); ctx.stroke();
    // Zzz (counter-flip so it reads left-to-right regardless of facing)
    ctx.save(); ctx.scale(this.dir, 1);
    ctx.fillStyle = 'rgba(255,255,255,0.6)'; ctx.font = `${16 * s}px system-ui`;
    const zz = Math.floor(this.t / 40) % 3;
    ctx.globalAlpha = 0.5 + 0.5 * Math.sin(this.t * 0.1);
    ctx.fillText('z'.toUpperCase().repeat(1 + zz), this.dir * 20 * s, -78 * s);
    ctx.restore();
  }
}

// ── canvas path helpers ──
function roundedRect(ctx, x, y, w, h, r) {
  r = Math.min(r, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}
function roundedBlob(ctx, x, y, w, h, r) { roundedRect(ctx, x, y, w, h, r); }
function triangle(ctx, x1, y1, x2, y2, x3, y3) {
  ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.lineTo(x3, y3); ctx.closePath();
}

// ── tiny WebAudio chirp ──
let _actx = null;
function chirp(species) {
  try {
    _actx = _actx || new (window.AudioContext || window.webkitAudioContext)();
    const o = _actx.createOscillator(), g = _actx.createGain();
    o.connect(g); g.connect(_actx.destination);
    const base = species === 'dog' ? 180 : 520;
    o.frequency.setValueAtTime(base, _actx.currentTime);
    o.frequency.exponentialRampToValueAtTime(base * 1.4, _actx.currentTime + 0.12);
    g.gain.setValueAtTime(0.0001, _actx.currentTime);
    g.gain.exponentialRampToValueAtTime(0.12, _actx.currentTime + 0.02);
    g.gain.exponentialRampToValueAtTime(0.0001, _actx.currentTime + 0.25);
    o.start(); o.stop(_actx.currentTime + 0.26);
  } catch (_) { /* audio optional */ }
}

// ─────────────────────────────────────────────────────── app wiring
let pet = null;

async function init() {
  // mode badge + consent copy
  try {
    const st = await (await fetch('/api/status')).json();
    const badge = $('#mode-badge');
    if (st.cloud_enabled) {
      badge.textContent = '☁︎ Cloud likeness';
      badge.className = 'badge badge-cloud';
      $('#consent').textContent =
        'Cloud likeness is on: your photo is sent to an AI service to read your ' +
        "pet's breed, colours and markings. By uploading you consent to that. " +
        'Photos are stored locally on this machine and are not used for health claims.';
    } else {
      badge.textContent = '✓ Local fun mode';
      badge.className = 'badge badge-local';
      $('#consent').textContent =
        'Fun mode: your photo stays on this machine — nothing is sent to the cloud. ' +
        'The pet is built from on-device colour analysis, so breed and markings are ' +
        'approximate. (Set an API key for a closer likeness.)';
    }
  } catch (_) { /* leave defaults */ }

  wireUpload();
  wireControls();
  loadGallery();
}

function wireUpload() {
  const dz = $('#dropzone');
  const input = $('#file-input');
  input.addEventListener('change', () => { if (input.files[0]) uploadFile(input.files[0]); });
  ['dragenter', 'dragover'].forEach((e) =>
    dz.addEventListener(e, (ev) => { ev.preventDefault(); dz.classList.add('drag'); }));
  ['dragleave', 'drop'].forEach((e) =>
    dz.addEventListener(e, (ev) => { ev.preventDefault(); dz.classList.remove('drag'); }));
  dz.addEventListener('drop', (ev) => {
    const f = ev.dataTransfer.files[0];
    if (f) uploadFile(f);
  });
}

async function uploadFile(file) {
  const status = $('#upload-status');
  status.hidden = false;
  status.className = 'upload-status busy';
  status.textContent = '🐾 Reading your pet…';

  const species = document.querySelector('input[name="species"]:checked')?.value || 'cat';
  const fd = new FormData();
  fd.append('file', file);
  fd.append('species', species);

  try {
    const res = await fetch('/api/pet/upload', { method: 'POST', body: fd });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error(err.detail || `Upload failed (${res.status})`);
    }
    const profile = await res.json();
    status.className = 'upload-status ok';
    status.textContent = '✓ Meet your new companion!';
    showPet(profile);
    loadGallery();
  } catch (e) {
    status.className = 'upload-status err';
    status.textContent = '⚠ ' + e.message;
  }
}

function showPet(profile) {
  $('#empty-hint').hidden = true;
  $('#pet-controls').hidden = false;
  $('#pet-name').value = profile.name || '';

  const canvas = $('#stage');
  if (pet) pet.stop();
  pet = new Pet(canvas, profile);
  pet.start();

  renderTraits(profile);
  $('#pet-note').textContent = profile.notes || '';
  updateVillageLink(profile);
}

// Point the "Visit your pet's village" button at the papercraft village, carrying the pet's
// REAL coat colour and species from the stored profile (primary_color is always a #rrggbb hex).
function updateVillageLink(profile) {
  const link = $('#village-link');
  if (!link) return;
  const coat = /^#[0-9a-fA-F]{6}$/.test(profile.primary_color) ? profile.primary_color : '#e0882e';
  const species = profile.species === 'dog' ? 'dog' : 'cat';
  // explicit index.html: FastAPI StaticFiles doesn't auto-serve a directory index
  link.href = `/static/village/index.html?species=${species}&coat=${encodeURIComponent(coat)}`;
  link.hidden = false;
}

function renderTraits(p) {
  const el = $('#trait-chips');
  const chip = (label, color) =>
    `<span class="trait">${color ? `<span class="swatch" style="background:${color}"></span>` : ''}${label}</span>`;
  const bits = [
    chip(p.species === 'dog' ? '🐶 Dog' : '🐱 Cat'),
    p.breed && p.breed !== 'unknown' ? chip(p.breed) : '',
    chip('coat', p.primary_color),
    p.secondary_color ? chip('markings', p.secondary_color) : '',
    chip('eyes', p.eye_color),
    chip(p.pattern),
    chip(p.build),
    chip(p.source === 'cloud' ? '☁︎ cloud' : '✓ local'),
  ].filter(Boolean);
  el.innerHTML = bits.join('');
}

function wireControls() {
  $('#stage').addEventListener('click', () => pet && pet.petMe());
  $('#btn-pet').addEventListener('click', () => pet && pet.petMe());
  $('#btn-walk').addEventListener('click', () => pet && (pet.setState('walk'), pet.nextAuto = 300));
  $('#btn-sit').addEventListener('click', () => pet && (pet.setState('sit'), pet.nextAuto = 300));
  $('#btn-sleep').addEventListener('click', () => pet && (pet.setState('sleep'), pet.nextAuto = 300));

  let nameTimer = null;
  $('#pet-name').addEventListener('input', (e) => {
    if (!pet) return;
    clearTimeout(nameTimer);
    const val = e.target.value;
    nameTimer = setTimeout(async () => {
      const fd = new FormData(); fd.append('name', val);
      await fetch(`/api/pet/${pet.p.id}/name`, { method: 'POST', body: fd }).catch(() => {});
      pet.p.name = val;
    }, 500);
  });
}

async function loadGallery() {
  try {
    const pets = await (await fetch('/api/pets')).json();
    const g = $('#gallery');
    g.innerHTML = pets.map((p) =>
      `<img class="thumb" src="/api/pet/${p.id}/image" title="${p.name || p.breed || p.species}" data-id="${p.id}" alt="${p.species}" />`
    ).join('');
    g.querySelectorAll('.thumb').forEach((img) =>
      img.addEventListener('click', async () => {
        const prof = await (await fetch(`/api/pet/${img.dataset.id}`)).json();
        showPet(prof);
      }));
  } catch (_) { /* gallery optional */ }
}

document.addEventListener('DOMContentLoaded', init);
