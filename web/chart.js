export function clock(seconds) {
  return [Math.floor(seconds / 60), Math.floor(seconds % 60)].map(v => String(v).padStart(2, '0')).join(':');
}

export function series(data, metric) {
  if (!data) return [];
  return data.series.map((v, i, points) => {
    if (metric !== 'rate') return v[metric];
    const last = points[Math.max(0, i - 9)];
    return i === 0 ? 0 : Math.round((v.completed - last.completed) * 60 / (v.t - last.t));
  });
}

const colours = ['#ff806d', '#49dfbd'];
const left = 34, right = 16;

export function chartPosition(canvas, x) {
  return Math.max(0, Math.min(1, (x - left) / (canvas.clientWidth - left - right)));
}

export function drawChart(cv, curves, scenario, time, incident) {
  const w = cv.clientWidth, h = cv.clientHeight, dpr = Math.min(devicePixelRatio, 2);
  if (!w || !h) return;
  if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) {
    cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr);
  }
  const g = cv.getContext('2d');
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, w, h);
  const hi = Math.max(1, ...curves[0], ...curves[1]);
  const step = hi > 1000 ? 500 : hi > 200 ? 50 : hi > 60 ? 10 : 5;
  const ticks = h < 104 ? 2 : 3;
  const max = Math.ceil(hi / (ticks * step)) * ticks * step;
  const x = t => left + t / scenario.duration * (w - left - right);
  const y = v => 10 + (1 - v / max) * (h - 31);
  g.font = '500 10px "Space Grotesk", sans-serif';
  g.textAlign = 'right'; g.textBaseline = 'middle';
  g.fillStyle = '#8194aa'; g.lineWidth = 1; g.strokeStyle = '#263242';
  for (let t = 0; t <= ticks; t++) {
    const value = t * max / ticks;
    g.fillText(value, left - 10, y(value));
    g.beginPath(); g.moveTo(left, y(value)); g.lineTo(w - right, y(value)); g.stroke();
  }
  g.textAlign = 'center';
  for (let t = 0; t <= scenario.duration; t += 600) g.fillText(`${t / 60}m`, x(t), h - 5);
  const at = x(scenario.incident.start);
  g.strokeStyle = '#ec947b99'; g.setLineDash([3, 4]);
  g.beginPath(); g.moveTo(at, 8); g.lineTo(at, y(0)); g.stroke(); g.setLineDash([]);
  g.textAlign = 'left'; g.fillStyle = '#fcaa96';
  g.fillText(incident, at + 6, 9);
  for (const [index, curve] of curves.entries()) {
    if (!curve.length) continue;
    const color = colours[index];
    const path = new Path2D();
    curve.forEach((value, i) => path.lineTo(x(i * scenario.frame_every), y(value)));
    g.strokeStyle = color; g.lineWidth = 1.65; g.lineJoin = 'round'; g.stroke(path);
    path.lineTo(x(scenario.duration), y(0)); path.lineTo(left, y(0)); path.closePath();
    const gradient = g.createLinearGradient(0, 5, 0, y(0));
    gradient.addColorStop(0, color + '28'); gradient.addColorStop(1, color + '02');
    g.fillStyle = gradient; g.fill(path);
  }
  g.strokeStyle = '#b9d3e896'; g.lineWidth = 1;
  g.beginPath(); g.moveTo(x(time), 4); g.lineTo(x(time), y(0)); g.stroke();
  for (const [index, curve] of curves.entries()) {
    if (!curve.length) continue;
    const frame = time / scenario.frame_every, i = Math.floor(frame);
    const v = curve[i] + ((curve[i + 1] ?? curve[i]) - curve[i]) * (frame - i);
    g.fillStyle = colours[index]; g.strokeStyle = '#111922'; g.lineWidth = 1.5;
    g.beginPath(); g.arc(x(time), y(v), 3.8, 0, 2 * Math.PI); g.fill(); g.stroke();
  }
}
