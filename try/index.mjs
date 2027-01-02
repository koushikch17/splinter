// The recorded run in eleven seconds: a wall of real words from the machine's memory, and the one that was wrong.
import run from './words.js';

const canvas = document.getElementById('wall'), pen = canvas.getContext('2d'), caption = document.getElementById('caption');
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches, many = value => value.toLocaleString('en');
const SEARCH = 2600, FOUND = 7200, FIXED = 9400, END = 10200;
const ease = part => { const x = Math.min(1, Math.max(0, part)); return x * x * (3 - 2 * x); };
let wall, start = 0, frame = 0;

// The words in rows, the wrong one among them, and for each the copy after which it fades.
function lay() {
  const ratio = devicePixelRatio || 1, wide = canvas.clientWidth, high = canvas.clientHeight, size = wide < 600 ? 12 : 15;
  canvas.width = wide * ratio; canvas.height = high * ratio;
  pen.setTransform(ratio, 0, 0, ratio, 0, 0);
  const columns = Math.max(2, Math.floor(wide / (size * 11.2))), rows = Math.floor(high / (size * 1.75)), count = columns * rows;
  const home = Math.floor(rows * 0.62) * columns + Math.floor(columns * 0.66);
  const cells = Array.from({length: count}, (_, n) => ({
    text: n === home ? run.sick : run.words[n * 37 % run.words.length],
    x: (n % columns + 0.5) * wide / columns, y: (Math.floor(n / columns) + 0.5) * high / rows,
    fades: n * 61 % count / count * 0.94, home: n === home}));
  wall = {wide, high, size, cells, big: Math.min(high * 0.34, wide / 10.4)};
}

function write(text, x, y, size, colour, seen = 1) {
  pen.globalAlpha = seen;
  pen.fillStyle = colour;
  pen.font = `600 ${size}px ui-monospace, "Cascadia Mono", Consolas, monospace`;
  pen.fillText(text, x, y);
}

function draw(now) {
  const {wide, high, size, cells, big} = wall, searched = (now - SEARCH) / (FOUND - SEARCH), grown = ease((now - FOUND) / 800);
  pen.clearRect(0, 0, wide, high);
  pen.textAlign = 'center';
  pen.textBaseline = 'middle';
  for (const cell of cells) {
    if (cell.home) continue;
    const since = searched - cell.fades, tested = since > -0.05 && since < 0;
    const seen = since < 0 ? 1 : Math.max(0.1, 1 - since * 9);
    write(cell.text, cell.x, cell.y, size, tested ? '#ffc14d' : '#aeb8b1', seen * (1 - grown));
  }
  const home = cells.find(cell => cell.home), well = now >= FIXED, go = (from, to) => from + (to - from) * grown;
  write(well ? run.healthy : run.sick, go(home.x, wide / 2), go(home.y, high / 2), go(size, big), well ? '#3ddc97' : now > FOUND - 500 ? '#ff6a3d' : '#aeb8b1');
}

function tell(now) {
  const copies = Math.min(run.search, Math.max(0, Math.ceil((now - SEARCH) / (FOUND - SEARCH) * run.search)));
  const text = now < SEARCH ? `Envoy is stuck. ${many(run.differ)} words in its machine's memory have changed.`
    : now < FOUND ? `Testing old values in copies of the machine: ${copies}`
      : now < FIXED ? 'One word is wrong.' : `Fixed. Paused for ${(run.held_us / 1000).toFixed(1)} ms, no restart.`;
  if (caption.textContent !== text) caption.textContent = text;
  caption.setAttribute('aria-live', now >= SEARCH && now < FOUND ? 'off' : 'polite');
}

function tick(time) {
  const now = calm ? END : time - start;
  draw(now);
  tell(now);
  if (now < END) frame = requestAnimationFrame(tick);
}

function play() {
  cancelAnimationFrame(frame);
  start = performance.now();
  frame = requestAnimationFrame(tick);
}

addEventListener('resize', () => { lay(); if (performance.now() - start > END || calm) draw(END); });
document.getElementById('again').onclick = play;
document.getElementById('again').hidden = calm;
lay();
play();
