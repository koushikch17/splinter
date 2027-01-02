// The recorded run of Envoy issue 50320, step by step. Every number of the run is read from judge/page/made/data.js.
/* global DATA */
import {makeField} from './field.mjs';
import {makeLane} from './lane.mjs';

const bug = DATA.cases.envoy, $ = id => document.getElementById(id), TILE = 8;
const many = value => value.toLocaleString('en'), hex = value => '0x' + value.toString(16), code = text => `<code>${text}</code>`;
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches, NAMES = {h: 'healthy', s: 'sick', v: 'void'};
const plain = bug.order.reduce((sum, page) => sum + page[1], 0), proofs = Object.values(bug.proof).flat().length;
const first = bug.search.findIndex(one => one[1] === 'h'), most = Math.max(...bug.search.map(one => one[2]));
const {answer, before, after, kept} = bug.heal;
const order = `vx machine heal MACHINE ${hex(bug.at)}:${bug.sick}:${bug.healthy}`;
const field = makeField($('field'), bug, TILE), lane = makeLane($('lane'));
const STOP = Symbol('another step was chosen');
let run = {}, at = 0, healed = false, playing = false, held = false;

const list = (...points) => `<ul>${points.map(point => `<li>${point}</li>`).join('')}</ul>`;
const facts = rows => `<dl>${rows.map(([number, text]) => `<dt>${number}</dt><dd>${text}</dd>`).join('')}</dl>`;
const bytes = value => `<span class="bytes">${value.match(/../g).map(one => `<i>${one}</i>`).join('')}</span>`;
const word = (value, note) => `<div class="word"><small>64-bit word at guest physical ${hex(bug.at)}</small>${bytes(value)}<small>${note}</small></div>`;

// Waits, stands still while the run is held, and leaves the step when another one was chosen.
async function wait(mine, ms) {
  for (let left = ms, was = performance.now(); left > 0 || held;) {
    await new Promise(done => setTimeout(done, Math.min(Math.max(left, 1), 40)));
    if (mine !== run) throw STOP;
    if (!held) left -= performance.now() - was;
    was = performance.now();
  }
}
const beat = (mine, ms) => wait(mine, calm ? 0 : ms);

async function glide(mine, ms, draw) {
  for (let passed = 0; passed < ms && !calm; passed += 16) { draw(passed / ms); await beat(mine, 16); }
  draw(1);
}

const STEPS = [{
  name: 'Stuck', stay: 6000, show: stuck, title: 'One wrong word in 512 MiB. Found, and rewritten while the machine runs.',
  text: 'Envoy runs, but refuses every new connection. Splinter starts copies of the stuck virtax machine, swaps in memory from a healthy point, and asks which copy works again.',
  how: list('The bug is real: <a href="https://github.com/envoyproxy/envoy/issues/50320">Envoy issue 50320</a>. The report says that the listener stays stuck until Envoy is restarted. A restart drops every client connected through it.',
    `${code('connection_limit')} takes one off its counter whenever a connection closes, also when it never counted that connection. Client A was counted, so the counter stood at 1. Two more connections came while the limit was switched off at runtime, and closed: 1 &minus; 2 = &minus;1. The counter is an unsigned 64-bit atomic, so it reads 2<sup>64</sup> &minus; 1, and that is over any limit.`,
    'Splinter gets two points and this health check: three new connections must be answered, and both processes must run. It knows nothing of Envoy, its source or its symbols.'),
}, {
  name: 'Compare', stay: 5000, show: compare, title: 'Compare a healthy point with a sick one',
  text: 'virtax captured the machine while Envoy worked, and again once it was stuck. The marked pages differ. Nearly all of that is normal work of the kernel, Envoy and Redis.',
  how: () => list('A point is virtax\'s snapshot with memory. Both points come from one machine, so a guest physical address means the same place in both.',
    'Words that look like pointers, in the sick or in the healthy value, are left out at first. An old pointer mostly leads to memory that holds something else by now, and kills the copy.',
    `The map shows the ${many(bug.order.length)} pages that differ in more than pointers. Each is drawn larger than its true share.`) + examples(),
}, {
  name: 'Search', stay: 4500, show: search, title: 'Ask copies which memory cures',
  text: `A copy starts from the sick point, with the healthy words of ${TILE} pages written in before a vCPU runs. Then the health check asks it. If it is healthy, a word that cures is among them.`,
  how: () => list('virtax\'s monitor is patched for this: it reads which bytes to take from the other point, and puts them in before the guest\'s first instruction. If they cannot all be put in, the copy does not start.',
    'Copies share the point\'s pages copy-on-write. Four run at once.',
    '<b>Void</b> means no usable answer: the guest hung or crashed, or a program in it died.',
    '<b>Sick</b> rules nothing out for good: another word in the group may break the program in a way that looks the same. So later rounds use other neighbours, and split the groups that were void. This run did not need them.',
    'Once a group cures, it is halved until one word is left: delta debugging, after Zeller.') + log(),
}, {
  name: 'Prove', stay: 5000, show: prove, title: 'It must cure, and it must break',
  text: 'A cure alone could be luck. So the same word must also break a healthy copy, and other words must cure nothing. If one of these fails, the word is refused and the running machine is not touched.',
  how: list('The reverse direction matters. In one nginx run the search took a word that only switched the limit off. It cured 8 of 8 sick copies, but its sick value did not break a healthy one, so it was refused.',
    'The result is written to a certificate. A second program, in Rust and without code from Splinter, works it out again from the raw records. Its tests list 6 changes that it does not notice.',
    `The word lies in Envoy's own memory: ${code(bug.name)}. Its values fit the connection counter.`),
}, {
  name: 'Heal', stay: 2600, show: heal, title: 'Now heal the running machine',
  text: 'The heal is practised on a fresh copy first. Then the monitor pauses the vCPUs, quiets the devices, compares the word, writes it, and lets the machine go on.',
  how: list(`${code('vx machine heal')} is our new command. It goes through the control node and the worker to the monitor. The ${answer.held_us} µs run from the request to pause until the machine ran again.`,
    'It takes up to 64 words, and writes all of them or none. If one has changed since the practice, nothing is written and it starts again with a new copy.',
    'It answers with the words that undo it. If the machine is not healthy afterwards, the heal is taken back, unless the word has changed again.',
    'This repairs the state and not the bug in Envoy: the same steps break it again.',
    'On new servers this was found, proved and healed on 10 of 10, with 100 heals of the running machine on each (<a href="https://github.com/koushikch17/splinter/actions/runs/53213161486">run 53213161486</a>).'),
}];

function examples() {
  const rows = bug.home_words.slice(0, 5).map(([where, sick, healthy]) => `<tr>${[hex(where), sick, healthy].map(one => `<td>${code(one)}</td>`).join('')}</tr>`);
  return `<h3>Five of the ${bug.home_words.length} words without pointers on one page</h3><div class="scroll" tabindex="0"><table><tr><th>guest physical address</th><th>sick point</th><th>healthy point</th></tr>${rows.join('')}</table></div><p class="note">The search does not look at what a value means, except to leave out pointers.</p>`;
}

function log() {
  const lines = bug.search.map(([block, came, words], n) => `${String(n + 1).padStart(3)}  sick + ${String(words).padStart(4)} healthy ${words === 1 ? 'word ' : 'words'}  ${(block >= 0 ? `block ${block}` : 'halving').padEnd(9)}  ${NAMES[came]}`);
  return `<h3>All ${bug.search.length} copies of the search</h3><pre class="log" tabindex="0">${lines.join('\n')}</pre>`;
}

function stuck() {
  $('over').className = 'corner';
  $('over').innerHTML = word(bug.sick, 'the healthy machine has 1 here');
  $('read').innerHTML = facts([[many(bug.words), 'words differ from the healthy point'], [bug.search.length, 'copies to find the one that matters'], [`${many(answer.held_us)} µs`, 'pause to rewrite it, and no process restarted']]);
  field.reset({color: 'sick', ring: true, to: $('over').firstChild});
}

async function compare(mine) {
  $('read').innerHTML = facts([[many(bug.pages), `of ${many(bug.memory_pages)} pages differ`], [many(bug.words), 'words of 8 bytes differ on them'], [many(plain), 'of these hold no pointer and are tried first']]);
  field.reset({shown: 0});
  await glide(mine, 2200, part => field.set({shown: part}));
}

async function search(mine) {
  const bars = bug.search.map(one => `<i style="height:${Math.round(8 + 92 * Math.log(one[2]) / Math.log(most))}%"></i>`).join('');
  $('read').innerHTML = `<p class="tried"><strong id="tried">0</strong> copies tried</p><div class="bars" id="bars" aria-hidden="true">${bars}</div>
    <p class="key"><span><i class="s"></i>sick</span><span><i class="v"></i>void</span><span><i class="h"></i>healthy</span></p><p class="small">A bar is one copy. Height: healthy words in it, log scale.</p>`;
  field.reset();
  const close = bug.search.findIndex(one => one[0] < 0), hot = [];
  for (let n = 0; n < close; n++) {
    field.mark(bug.search[n][0], 'hot');
    hot.push(n);
    await beat(mine, n < 8 ? 190 : 62);
    if (hot.length === 4) settle(hot.shift());
  }
  while (hot.length) { await beat(mine, 120); settle(hot.shift()); }
  await beat(mine, 900);
  await halve(mine, close);
}

function settle(n) {
  const [block, came] = bug.search[n];
  if (block >= 0) field.mark(block, came);
  $('bars').children[n].className = came;
  $('tried').textContent = n + 1;
}

async function approach(mine, block) {
  const target = field.near(block), from = field.whole;
  await glide(mine, 1300, part => {
    const zoom = target.zoom ** part, share = (1 - 1 / zoom) / (1 - 1 / target.zoom);
    field.set({cam: {zoom, x: from.x + (target.x - from.x) * share, y: from.y + (target.y - from.y) * share}});
  });
}

// Which half was asked follows from the records: a group is split in the middle, in the order of the addresses.
async function halve(mine, close) {
  const [block, , total] = bug.search[first], inside = bug.order.slice(block * TILE, block * TILE + TILE);
  await approach(mine, block);
  $('scale').textContent = $('field').clientWidth > 500 ? 'number: words on the page that hold no pointer' : '';
  const page = inside.findIndex(one => one[0] === Math.floor(bug.at / 4096));
  const cause = inside.slice(0, page).reduce((sum, one) => sum + one[1], 0) + bug.home_words.findIndex(one => one[0] === bug.at);
  $('over').className = 'lower';
  $('over').innerHTML = `<p class="left"><strong id="left">${total}</strong> <span id="left-text">words on these ${TILE} pages, in order of address</span></p><div class="cells" id="cells">${'<i></i>'.repeat(total)}</div>`;
  const cells = [...$('cells').children];
  let low = 0, high = total, other = [];
  for (let n = close; n < bug.search.length; n++) {
    const [, came, size] = bug.search[n], middle = low + Math.floor((high - low) / 2), upper = (cause >= middle) === (came === 'h');
    let half = upper ? [middle, high] : [low, middle];
    // Two halves run at once, so the sick one can answer after the one that cures.
    if (half[1] - half[0] !== size) half = other;
    const some = cells.slice(...half);
    if (some.length !== size) console.error('The halves do not fit the record', n);
    some.forEach(one => one.classList.add('hot'));
    await beat(mine, 420);
    some.forEach(one => one.classList.remove('hot'));
    settle(n);
    if (came !== 'h') { some.forEach(one => one.classList.add('out')); continue; }
    cells.forEach((one, k) => one.classList.toggle('out', k < half[0] || k >= half[1]));
    other = upper ? [low, middle] : [middle, high];
    [low, high] = half;
    $('left').textContent = size;
    $('left-text').textContent = size === 1 ? 'word left' : 'words left: this half cures';
  }
  cells[cause].className = 'it';
  await beat(mine, 500);
  $('over').insertAdjacentHTML('beforeend', `<p class="found">${code(hex(bug.at))} <span>${code(bug.sick)} &rarr; ${code(bug.healthy)}</span></p>`);
}

async function prove(mine) {
  const rows = [['cure', 'h', 'sick copy', `+ ${code(bug.healthy)}`, 'must become healthy'], ['reverse', 's', 'healthy copy', `+ ${code(bug.sick)}`, 'must become sick'], ['random', 's', 'sick copy', '+ one other word, a different one each time', 'must stay sick']];
  $('over').className = 'full';
  $('over').innerHTML = rows.map(([key, , what, plus, must]) => `<div class="trial" id="${key}"><p><b>${what}</b> ${plus}<small>${must}</small></p><div class="copies">${'<i></i>'.repeat(bug.proof[key].length)}</div><strong></strong></div>`).join('');
  $('read').innerHTML = `<p class="tried"><strong>${proofs}</strong> more copies</p><p>Each box is a copy of the machine, started only for this question. With the search that makes ${bug.search.length + proofs}.</p><p>The word under test:<br>${code(hex(bug.at))}, ${bug.name}</p>`;
  field.reset({color: 'v'});
  await beat(mine, 600);
  for (const [key, good] of rows) {
    const row = $(key), came = bug.proof[key], boxes = row.querySelectorAll('.copies i');
    for (let n = 0; n < came.length; n++) {
      await beat(mine, 170);
      boxes[n].className = came[n];
      boxes[n].textContent = NAMES[came[n]];
    }
    row.querySelector('strong').textContent = `${came.filter(one => one === good).length} of ${came.length}`;
    await beat(mine, 500);
  }
}

const PHASES = ['Practise on a fresh copy', 'Pause the vCPUs, quiet the devices', `Compare: still ${code(bug.sick)}?`, `Write ${code(bug.healthy)} in one store`, 'Let the machine go on'];

function heal(mine) {
  $('over').className = 'full';
  $('over').innerHTML = word(bug.sick, bug.name) + `<ol id="phases">${PHASES.map(one => `<li>${one}</li>`).join('')}</ol>`;
  $('read').innerHTML = `<p>Envoy has refused connections all along. Client A is still connected.</p><pre>$ ${order.replaceAll(':', ':<wbr>')}</pre>`;
  field.reset({color: 'v', ring: true});
  return healed ? rewrite(mine) : undefined;
}

async function rewrite(mine) {
  $('scale').textContent = `slowed down: the pause was ${answer.held_us} µs`;
  const steps = [...$('phases').children], cells = [...$('over').querySelectorAll('.bytes i')], now = bug.healthy.match(/../g);
  for (let n = 0; n < steps.length; n++) {
    steps[n].className = 'now';
    if (n === 1) { lane.hold(true); document.body.classList.add('paused'); }
    if (n === 3) cells.forEach((cell, k) => { cell.className = 'new'; cell.textContent = now[k]; });
    await beat(mine, n ? 800 : 1100);
    steps[n].className = 'done';
  }
  lane.hold(false);
  scene(true);
  const old = kept['the client connected since before the bug gets'], stored = kept['values stored after the healthy point, and there'];
  $('read').innerHTML = `<p class="tried"><strong>${many(answer.held_us)} µs</strong> paused</p><ul class="kept">
    <li>new connections: ${before.health} &rarr; <b>${after.health}</b></li><li>client A: ${code(old.before)} before, ${code(old.after)} after</li>
    <li>same PIDs: ${after.programs}</li><li>same start of the machine</li><li>Redis: ${stored.after} of 20 later values still there</li></ul>`;
  $('title').textContent = 'Envoy accepts again. Nothing was restarted.';
  $('text').textContent = 'One word was written into the running machine. Client A, connected since before the bug, kept its connection.';
  // Also without motion, so that a second press of the button does not leave the result at once.
  await wait(mine, 700);
}

function scene(well) {
  document.body.className = well ? 'well' : 'sick';
  $('lane-new').textContent = well ? 'new clients, accepted' : 'new clients, refused';
  $('count').textContent = well ? bug.healthy : bug.sick;
  lane.set(well);
}

const healing = () => healed && playing;

function buttons() {
  const last = at === STEPS.length - 1;
  [...$('steps').children].forEach((one, n) => { if (n === at) one.setAttribute('aria-current', 'step'); else one.removeAttribute('aria-current'); });
  $('next').setAttribute('aria-disabled', healing());
  $('back').hidden = at === 0;
  $('next').textContent = last ? (healing() ? 'The heal runs' : healed ? 'To the start' : 'Run the heal') : at ? `Next: ${STEPS[at + 1].name.toLowerCase()}` : 'Step by hand';
  $('play').textContent = playing ? (held ? 'Go on' : 'Pause') : last && healed ? 'Play it again' : at ? 'Play from here' : 'Play the recorded run';
}

async function go(to, cure = false) {
  const mine = run = {}, step = STEPS[to];
  at = to;
  healed = cure;
  held = false;
  lane.hold(false);
  $('title').textContent = step.title;
  $('text').textContent = step.text;
  $('how-title').textContent = `How it works underneath: ${step.name.toLowerCase()}`;
  $('how').innerHTML = typeof step.how === 'function' ? step.how() : step.how;
  $('whose').textContent = to === 3 ? 'Copies of the machine' : 'Guest memory, 512 MiB';
  $('scale').textContent = to < 3 ? `a row is 2 MiB; the ${many(bug.order.length)} pages shown differ in more than pointers` : '';
  $('over').className = $('over').innerHTML = '';
  scene(false);
  buttons();
  try {
    await step.show(mine);
    if (!playing || mine !== run) return;
    if (healed) { playing = false; buttons(); return; }
    await wait(mine, step.stay);
    if (at < STEPS.length - 1) go(at + 1); else go(at, true);
  } catch (error) { if (error !== STOP) throw error; }
}

// On a narrow screen the picture lies below the buttons: bring the title to the top, so that both are seen.
const show = () => { if (innerWidth <= 900) document.querySelector('.say').scrollIntoView({behavior: calm ? 'auto' : 'smooth'}); };
const byHand = (to, cure) => { playing = false; go(to, cure); show(); };
// The heal is played to its end, so a second press does not throw the reader back to the start.
const next = () => {
  if (healing()) return;
  if (at < STEPS.length - 1) byHand(at + 1); else if (healed) byHand(0); else { playing = true; go(at, true); show(); }
};
const motion = () => { $('still').textContent = lane.still ? 'Move the dots' : 'Stop the dots'; };

$('steps').innerHTML = STEPS.map((one, n) => `<button data-step="${n}">${n + 1}. ${one.name}</button>`).join('');
$('run').textContent = `A recording of ${bug.run.day}, not in real time. virtax ${bug.run.virtax.slice(0, 7)}, host kernel ${bug.run.kernel}`;
$('steps').onclick = event => { const to = event.target.dataset.step; if (to) byHand(Number(to)); };
$('back').onclick = () => { byHand(at - 1); if (!at) $('next').focus(); };
$('next').onclick = next;
$('play').onclick = () => {
  if (playing) { held = !held; lane.hold(held || document.body.classList.contains('paused')); buttons(); return; }
  playing = true;
  show();
  go(at === STEPS.length - 1 ? (healed ? 1 : at) : at || 1, at === STEPS.length - 1 && !healed);
};
$('still').onclick = () => { lane.turn(); motion(); };
addEventListener('keydown', event => {
  if (event.target.closest?.('pre, .scroll, figure') || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
  if (event.key === 'ArrowRight' && !(at === STEPS.length - 1 && healed)) next();
  if (event.key === 'ArrowLeft' && at) byHand(at - 1);
});
motion();
go(0);
