// First what happened, then the recorded run in fifteen seconds: a wall of real words from the machine's memory, and the one that was wrong.
import run from './words.js';

const canvas = document.getElementById('wall'), pen = canvas.getContext('2d'), caption = document.getElementById('caption');
const intro = document.getElementById('intro'), show = document.getElementById('show'), more = document.getElementById('more');
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches, many = value => value.toLocaleString('en');
const SEARCH = 3800, FOUND = 9000, FIXED = 14000, INVITE = 15800, END = 16600;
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
  const moved = ease((now - INVITE) / 700), free = wide - (more.offsetWidth ? more.offsetWidth + 30 : 0); // what the window leaves
  const middle = (wide + (free - wide) * moved) / 2, tall = big + (Math.min(big, free / 10.4) - big) * moved;
  write(well ? run.healthy : run.sick, go(home.x, middle), go(home.y, high / 2), go(size, tall), well ? '#3ddc97' : now > FOUND - 500 ? '#ff6a3d' : '#aeb8b1');
}

function put(id, text) {
  const place = document.getElementById(id);
  if (place.textContent !== text) place.textContent = text;
}

// What is seen, in one line above the picture and two below it.
function tell(now) {
  const copies = Math.min(run.search, Math.max(1, Math.ceil((now - SEARCH) / (FOUND - SEARCH) * run.search)));
  const [what, title, why] = now < SEARCH
    ? ['Real memory of the stuck machine. Each number is one word.', `${many(run.differ)} words have changed. Which one is wrong?`, 'You see a few of them. Most changed because the machine was working, and that is fine.']
    : now < FOUND
      ? ['Yellow: put back to its old value in a copy.', `Trying copy ${copies} of ${run.search}`, 'If clients still cannot connect to that copy, the words it put back were not enough.']
      : now < FIXED
        ? ['The wrong word', 'Found: this one word keeps Envoy stuck.', 'It fits Envoy\u2019s count of open connections. It fell below zero, which reads as the largest number there is. So Envoy thinks it is full.']
        : ['The same word, put right', 'Fixed. New clients can connect again.', `Splinter wrote the healthy value into the running machine. It paused for ${(run.held_us / 1000).toFixed(1)} ms and was not restarted.`];
  put('what', what);
  put('caption', title);
  put('why', why);
  caption.parentElement.setAttribute('aria-live', now >= SEARCH && now < FOUND ? 'off' : 'polite');
}

function tick(time) {
  const now = calm ? END : time - start;
  more.hidden = now < INVITE;
  draw(now);
  tell(now);
  if (now < END) frame = requestAnimationFrame(tick);
}

function play() {
  cancelAnimationFrame(frame);
  intro.hidden = true;
  show.hidden = false;
  more.hidden = true;
  lay();
  scrollTo(0, 0);
  start = performance.now();
  frame = requestAnimationFrame(tick);
}

function back() {
  cancelAnimationFrame(frame);
  show.hidden = true;
  intro.hidden = false;
  document.getElementById('start').focus();
}

// Types the example into the window: the commands letter by letter, the answers at once. Each line keeps its place.
async function type(place) {
  const wait = time => new Promise(done => setTimeout(done, time));
  const lines = [...place.children], texts = lines.map(line => line.textContent);
  for (const line of lines) { line.textContent = ''; line.className = ''; }
  for (const [n, line] of lines.entries()) {
    const typed = line.tagName === 'B';
    lines[n - 1]?.classList.remove('now');
    line.className = 'now';
    line.textContent = typed ? '> ' : '';
    await wait(typed ? 600 : 250);
    for (let end = 3; typed && end <= texts[n].length; end++) { line.textContent = texts[n].slice(0, end); await wait(75); }
    line.textContent = texts[n];
  }
}

addEventListener('resize', () => {
  if (show.hidden) return;
  lay();
  if (performance.now() - start > END || calm) draw(END);
});
addEventListener('keydown', event => {
  if (event.key === 'Escape' && !show.hidden) back();
  if (event.key !== ' ' || event.repeat || event.target.closest('a, button')) return;
  if (!intro.hidden) {
    event.preventDefault();
    play();
  }
});
document.getElementById('start').onclick = play;
document.getElementById('back').onclick = back;
document.getElementById('again').onclick = play;
document.getElementById('again').hidden = calm;
if (!calm) type(document.getElementById('typed'));
