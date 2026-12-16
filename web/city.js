// One camera and one cached streetscape for both counterfactuals.
const cos = Math.cos(.49), sin = Math.sin(.49), pitch = .71;
const traffic = ['#4ce3ce', '#81e9b1', '#ffca65', '#ff8951', '#ff5048'];
const lights = ['#86ffef', '#acffce', '#ffe48b', '#ffb372', '#ff7870'];
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const mix = (a, b, t) => a + (b - a) * t;

function random(seed) {
  return () => {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return seed / 4294967296;
  };
}

function polygon(g, points, fill, stroke) {
  g.beginPath();
  for (const [x, y] of points) g.lineTo(x, y);
  g.closePath();
  g.fillStyle = fill;
  g.fill();
  if (stroke) {
    g.strokeStyle = stroke;
    g.lineWidth = .55;
    g.stroke();
  }
}

function streetScene(cv, project, scale, city) {
  const g = cv.getContext('2d');
  const n = city.n, art = city.scenario.arterials;
  const seed = city.scenario.city_seed;
  const quad = (x, y, w, h, z = 0) => [
    project(x, y, z), project(x + w, y, z), project(x + w, y + h, z), project(x, y + h, z),
  ];
  // Subtle shoulders and lane separators remain visible even on empty roads.
  g.fillStyle = '#0c1726';
  g.fillRect(0, 0, cv.width, cv.height);
  for (let i = -5; i < n + 5; i++) {
    for (const vertical of [true, false]) {
      const [x, y] = vertical ? project(i, -6) : project(-6, i);
      const [u, v] = vertical ? project(i, n + 6) : project(n + 6, i);
      g.beginPath(); g.moveTo(x, y); g.lineTo(u, v);
      const w = scale * (art.includes(i) ? .256 : .16);
      for (const [colour, width] of [['#243a4e', w], ['#101e2e', w - 1.2], ['#475866', .55]]) {
        g.lineWidth = width;
        g.strokeStyle = colour;
        if (width < 1) g.setLineDash([2.8, 3.2]);
        g.stroke();
        g.setLineDash([]);
      }
    }
  }

  const buildings = [];
  for (let x = -5; x < n + 4; x++) for (let y = -5; y < n + 4; y++) {
    const p = project(x + .5, y + .5);
    if (p[0] < -scale || p[0] > cv.width + scale || p[1] < -scale || p[1] > cv.height + 2 * scale) continue;
    const rnd = random(seed + 8971 * (x + 7) + (y + 10) * 34221);
    const gap = i => art.includes(i) ? .163 : .115;
    const left = x + gap(x), top = y + gap(y);
    const w = 1 - gap(x) - gap(x + 1), h = 1 - gap(y) - gap(y + 1);
    polygon(g, quad(left, top, w, h), '#122031', '#42566b');
    const park = rnd() < .105;
    if (park) polygon(g, quad(left + .02, top + .02, w - .04, h - .04), '#0c2b2e');
    const count = park ? 28 : 4;
    for (let i = 0; i < count; i++) {
      const [tx, ty] = project(left + w * rnd(), top + h * rnd());
      const r = scale * (.019 + rnd() * (park ? .075 : .03));
      g.fillStyle = '#091722';
      g.beginPath(); g.arc(tx, ty, r, 0, 2 * Math.PI); g.fill();
      g.fillStyle = rnd() > .4 ? '#164340' : '#195056';
      g.beginPath(); g.arc(tx - .28 * r, ty - .38 * r, .84 * r, 0, 2 * Math.PI); g.fill();
    }
    if (park) continue;
    const nx = rnd() < .35 ? 3 : 2, ny = rnd() < .32 ? 3 : 2;
    const downtown = Math.hypot(x - 5.1, y - 4.6) < 4;
    for (let a = 0; a < nx; a++) for (let b = 0; b < ny; b++) {
      const bx = left + .03 + a * w / nx;
      const by = top + .03 + b * h / ny;
      const bw = w / nx - .05 - rnd() * .043, bh = h / ny - .05 - rnd() * .039;
      const tower = rnd() < (downtown ? .105 : .025);
      const z = .045 + rnd() * .14 + (tower ? .19 + rnd() * .42 : 0);
      const depth = project(bx + bw, by + bh)[1];
      buildings.push({bx, by, bw, bh, z, tower, depth, key: Math.floor(rnd() * 100000)});
    }
  }
  for (const {bx, by, bw, bh, z, tower, key} of buildings.sort((a, b) => a.depth - b.depth)) {
    const rnd = random(key);
    const [a, , c, d] = quad(bx, by, bw, bh);
    const roof = quad(bx, by, bw, bh, z);
    const [A, , C, D] = roof;
    const light = Math.floor(rnd() * 18);
    polygon(g, [a, d, D, A], `rgb(${12 + light / 2},${23 + light / 2},${37 + light})`, '#0b121d');
    polygon(g, [d, c, C, D], `rgb(${18 + light / 2},${33 + light / 2},${54 + light})`, '#091624');
    const warm = rnd() > .76;
    for (let f = .04; f < z; f += .044) {
      const floors = Math.ceil(bw / .042);
      for (let j = 1; j < floors; j++) {
        if (rnd() > .31) continue;
        const [u, v] = project(bx + bw * j / floors, by + bh, f);
        g.fillStyle = warm ? '#ecc890a1' : rnd() > .65 ? '#98d6fbad' : '#417ca5aa';
        g.fillRect(u, v, Math.max(.7, scale * .019), Math.max(.65, scale * .012));
      }
    }
    polygon(g, roof, `rgb(${28 + light},${46 + light},${68 + light})`, '#57718b');
    polygon(g, quad(bx + bw * .2, by + bh * .2, bw * .34, bh * .38, z + .009), '#1a2a3c', '#4a637e');
    if (tower) {
      polygon(g, quad(bx + bw * .33, by + bh * .35, bw * .45, bh * .44, z + .03), '#405d77', '#6f8296');
      if (rnd() < .54) {
        g.fillStyle = '#ff8f6c'; g.fillRect(A[0], A[1] - 1.5, 1.1, 1.1);
      }
    }
  }
}

function roads(city, project, scale) {
  const pts = Array.from({length: city.n ** 2}, (_, i) => project(i % city.n, Math.floor(i / city.n)));
  return city.edges.map(({u, v, lanes, cap}) => {
    const dx = pts[v][0] - pts[u][0], dy = pts[v][1] - pts[u][1];
    const len = Math.hypot(dx, dy);
    const px = -dy / len, py = dx / len;
    const off = (lanes === 1 ? .038 : .055) * scale;
    return {dx, dy, px, py, lanes, cap, x: pts[u][0] + px * off, y: pts[u][1] + py * off};
  });
}

// Frames contain actual road occupancies and cumulative crossings. Interpolate
// flow within the sample interval; a blocked lane doesn't get a moving texture.
function drawTraffic(g, links, scale, frame, data) {
  const i = Math.min(Math.floor(frame), data.frames.length - 2), frac = clamp(frame - i, 0, 1);
  const groups = traffic.map(() => ({halo: new Path2D(), cars: new Path2D()}));
  const w = clamp(scale / 50, .62, 3);
  for (let j = 0; j < links.length; j++) {
    const count = mix(data.frames[i][j], data.frames[i + 1][j], frac);
    if (count < .1) continue;
    const departed = mix(data.flows[i][j], data.flows[i + 1][j], frac);
    const {x, y, dx, dy, px, py, cap, lanes} = links[j];
    const ratio = count / cap;
    const group = groups[ratio < .25 ? 0 : ratio < .43 ? 1 : ratio < .65 ? 2 : ratio < .9 ? 3 : 4];
    group.halo.moveTo(x + dx * .06, y + dy * .06);
    group.halo.lineTo(x + dx * .94, y + dy * .94);
    const length = clamp(.63 / (count / lanes + 1), .019, .075);
    const spacing = .88 / Math.max(2, count / lanes);
    const entered = Math.floor(departed + count);
    for (let k = Math.floor(departed); k < entered; k++) {
      const t = Math.max(.08, .96 - (k + 1 - departed) / lanes * spacing);
      const lane = lanes > 1 ? (k % 2 - .5) * 2.18 * w : 0;
      const u = x + dx * t + px * lane, v = y + dy * t + py * lane;
      group.cars.moveTo(u, v);
      group.cars.lineTo(u - dx * length, v - dy * length);
    }
  }
  g.lineCap = 'round';
  for (const [key, {halo, cars}] of groups.entries()) {
    g.strokeStyle = traffic[key];
    for (const [width, opacity] of [[10, .045], [5, .1], [2.5, .21]]) {
      g.lineWidth = w * width; g.globalAlpha = opacity * (key >= 3 ? 2.2 : 1);
      g.stroke(halo);
    }
    g.globalAlpha = .4; g.lineWidth = 2.7 * w; g.stroke(cars);
    g.globalAlpha = 1; g.lineWidth = 1.26 * w; g.strokeStyle = lights[key]; g.stroke(cars);
  }
}

export const nameOf = ([r, c]) => `${String.fromCharCode(65 + c)}${r + 1}`;

export class CityView {
  constructor(el, choose) {
    this.panels = [...el.querySelectorAll('.map')];
    this.choose = choose;
    this.reset();
    for (const map of this.panels) {
      const cv = map.querySelector('canvas');
      let drag;
      cv.onpointerdown = e => {
        if (!this.scene || e.button !== 0 || !e.isPrimary) return;
        drag = {x: e.clientX, y: e.clientY, cx: this.cx, cy: this.cy, id: e.pointerId};
        cv.setPointerCapture(e.pointerId);
      };
      cv.onpointermove = e => {
        if (!this.scene || !e.isPrimary) return;
        if (drag) {
          if (drag.id !== e.pointerId || Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < 4) return;
          const [a, b] = this.unproject(e.clientX - drag.x, e.clientY - drag.y);
          this.cx = clamp(drag.cx - a, 0, this.city.n - 1);
          this.cy = clamp(drag.cy - b, 0, this.city.n - 1);
          this.mark(null);
        } else {
          this.mark(this.nearest(e.offsetX, e.offsetY));
        }
      };
      cv.onpointerup = e => {
        if (!drag || drag.id !== e.pointerId) return;
        const moved = Math.hypot(e.clientX - drag.x, e.clientY - drag.y);
        drag = null;
        const node = this.nearest(e.offsetX, e.offsetY);
        if (moved < 5 && node) this.choose(node);
      };
      cv.onpointercancel = cv.onlostpointercapture = e => {
        if (drag?.id === e.pointerId) drag = null;
      };
      cv.onpointerleave = () => this.mark(null);
    }
  }

  reset(city = this.city) {
    this.zoom = 1;
    const [row, col] = city?.scenario.incident.node ?? [5, 5];
    this.cx = col; this.cy = row;
  }

  unproject(x, y) {
    return [(x * cos - y / pitch * sin) / this.scale, (x * sin + y / pitch * cos) / this.scale];
  }

  nearest(x, y) {
    const [dx, dy] = this.unproject(x - this.w / 2, y - this.h * .54);
    const r = Math.round(dy + this.cy), c = Math.round(dx + this.cx);
    if (Math.min(r, c) < 0 || Math.max(r, c) >= this.city.n) return null;
    const [u, v] = this.project(c, r);
    return Math.hypot(x - u, y - v) < this.scale * .36 ? [r, c] : null;
  }

  mark(node) {
    for (const map of this.panels) {
      const tag = map.querySelector('.hover');
      tag.hidden = !node;
      if (node) {
        const [x, y] = this.project(node[1], node[0]);
        tag.style.left = `${x}px`; tag.style.top = `${y}px`;
        tag.textContent = nameOf(node);
      }
    }
  }

  prepare(city, width, height, dpr) {
    this.w = width; this.h = height;
    this.city = city;
    this.scale = Math.max(width / 10.6, height / 8.2) * this.zoom;
    const s = this.scale;
    this.project = (x, y, z = 0) => [
      width / 2 + s * ((x - this.cx) * cos + (y - this.cy) * sin),
      height * .54 + s * (pitch * ((y - this.cy) * cos - (x - this.cx) * sin) - z),
    ];
    const layer = document.createElement('canvas');
    layer.width = width * dpr; layer.height = height * dpr;
    layer.getContext('2d').scale(dpr, dpr);
    streetScene(layer, this.project, s, city);
    this.scene = layer;
    this.links = roads(city, this.project, s);
  }

  draw(city, base, alt, time) {
    if (!base) return;
    const visible = this.panels.find(map => map.offsetWidth);
    if (!visible) return;
    const width = visible.offsetWidth, height = visible.offsetHeight;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const key = [width, height, dpr, this.zoom, this.cx, this.cy].join(':');
    if (this.key !== key || this.city !== city) {
      this.prepare(city, width, height, dpr);
      this.key = key;
    }
    for (const [index, map] of this.panels.entries()) {
      if (!map.offsetWidth) continue;
      const cv = map.querySelector('canvas'), g = cv.getContext('2d', {alpha: false});
      if (cv.width !== this.scene.width || cv.height !== this.scene.height) {
        cv.width = this.scene.width; cv.height = this.scene.height;
      }
      g.setTransform(1, 0, 0, 1, 0, 0);
      g.drawImage(this.scene, 0, 0);
      g.scale(dpr, dpr);
      const sc = city.scenario;
      const data = index && time >= sc.incident.start ? alt : base;
      if (data) drawTraffic(g, this.links, this.scale, time / sc.frame_every, data);
      const pin = map.querySelector('.pin');
      const [r, c] = data?.plan?.[0]?.node ?? sc.incident.node;
      const [x, y] = this.project(c, r);
      const cleared = sc.incident.end < sc.duration && time >= sc.incident.end;
      pin.hidden = !data || time < sc.incident.start || (cleared && !data.plan?.length);
      pin.style.left = `${x}px`; pin.style.top = `${y}px`;
    }
  }
}
