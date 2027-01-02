// The recorded run of Envoy issue 50320, step by step. Every number of the run is read from judge/page/made/data.js.
/* global DATA */
const bug = DATA.cases.envoy, $ = id => document.getElementById(id), wait = ms => new Promise(done => setTimeout(done, ms));
const many = value => value.toLocaleString('en'), hex = value => '0x' + value.toString(16);
const plain = bug.order.reduce((sum, page) => sum + page[1], 0), TILE = 8, blocks = Math.ceil(bug.order.length / TILE);
const first = bug.search.findIndex(one => one[1] === 'h'), cured = bug.search[first], NAMES = {h: 'healthy', s: 'sick', v: 'void'};
const died = bug.search.filter(one => one[1] === 'v').length, {answer, before, after, kept} = bug.heal;
const order = `vx machine heal MACHINE ${hex(bug.at)}:${bug.sick}:${bug.healthy}`;
let turn = 0, at = 0, healed = false;

const list = (...points) => `<ul>${points.map(point => `<li>${point}</li>`).join('')}</ul>`;
const table = (head, rows) => `<div class="scroll"><table><tr>${head.map(one => `<th>${one}</th>`).join('')}</tr>${rows.map(row => `<tr${row.mark ? ' class="mark"' : ''}>${row.cells.map(one => `<td>${one}</td>`).join('')}</tr>`).join('')}</table></div>`;
const code = text => `<code>${text}</code>`;

const STEPS = [{
  name: 'Failure', title: 'Envoy refuses every new connection',
  text: `<p>${code('connection_limit')} takes one off its counter whenever a connection closes, also when it never counted that connection. Here client A was counted, so the counter stood at 1. Two more connections came while the limit was switched off at runtime, and closed: <b class="one">1 &minus; 2 = &minus;1</b>.</p>
    <p>The counter is an unsigned 64-bit atomic, so it now reads ${code('0x' + bug.sick)}, or <span class="one">2<sup>64</sup> &minus; 1</span>. That is over any limit. Both processes still run, and client A still gets answers.</p>`,
  how: list('The bug is real: <a href="https://github.com/envoyproxy/envoy/issues/50320">Envoy issue 50320</a>. The report says that the listener stays stuck until Envoy is restarted.',
    'A restart cures it, but drops every client connected through Envoy.',
    'The health check opens three new connections and wants an answer on each. That is all Splinter is told about the program. It does not know Envoy, its source or its symbols.'),
}, {
  name: 'Diff', title: 'Compare two points of the same machine',
  text: `<p>The machine was captured while it was healthy, and again once it was sick. Of ${many(bug.memory_pages)} guest pages, <b>${many(bug.pages)} differ, with ${many(bug.words)} words</b> of 8 bytes. Nearly all of that is normal work of the kernel, Envoy and Redis.</p>`,
  show: memory,
  how: list('A point is virtax\'s snapshot with memory. Both points come from one machine, so a guest physical address means the same place in both.',
    `Words that look like pointers, in the sick or in the healthy value, are left out at first. An old pointer mostly leads to memory that holds something else by now, and kills the copy. That leaves ${many(plain)} words on ${many(bug.order.length)} pages.`),
}, {
  name: 'Search', title: 'Start copies with some words swapped',
  text: `<p>Each copy starts from the sick point, with the healthy values of ${TILE} pages written into its memory before a vCPU runs. Then the health check asks it. <b>Healthy</b> means that the cause is among those words. <b>Sick</b> rules nothing out for good, and <b>void</b> means that the copy crashed or hung.</p>`,
  show: search,
  how: list('virtax\'s monitor is patched for this: it reads which bytes to take from the other point, and puts them in before the guest\'s first instruction. If they cannot all be put in, the copy does not start.',
    'Copies share their memory copy-on-write, so each costs little more than what it changes. Four run at once.',
    'A group that stays sick can still hold the cure, because another word in it may break the program in a way that looks the same. So later rounds use other neighbours, and split the groups that were void. This run did not need them.',
    `Once a group cures, it is halved until one word is left: delta debugging, after Zeller.`),
}, {
  name: 'Proof', title: 'Test the word in both directions',
  text: `<p>A cure alone could be luck. So the same word must also <b>break</b> a healthy copy, and other words, a different one each time, must cure nothing. Unless both directions hold 8 of 8 times and no other word cures, the word is refused and the running machine is not touched.</p>`,
  show: proof,
  how: list('The reverse direction matters. In one nginx run the search took a word that only switched the limit off. It cured 8 of 8 sick copies, but its sick value did not break a healthy one, so it was refused.',
    'The result is written to a certificate. A second program, in Rust and without code from Splinter, works it out again from the raw records.',
    `The word lies in Envoy's own memory: ${code(bug.name)}. Its values fit the connection counter.`),
}, {
  name: 'Heal', title: 'Rewrite the word in the running machine',
  text: `<p>The heal is practised first, on a fresh copy of the machine as it is now. Then the monitor pauses the vCPUs, compares the word with the value it should hold, writes, and lets the machine go on.</p><pre>$ ${order}</pre>`,
  show: heal,
  how: list(`${code('vx machine heal')} is our new command. It goes through the control node and the worker to the monitor.`,
    'It takes up to 64 words, and writes all of them or none. If one has changed since the practice, nothing is written and it starts again with a new copy.',
    'It answers with the words that undo it. If the machine is not healthy afterwards, the heal is taken back.',
    'This repairs the state and not the bug in Envoy: the same steps break it again.'),
}];

function memory(box) {
  const near = bug.home_words.slice(0, 5).map(([where, sick, healthy]) => ({cells: [hex(where), sick, healthy].map(code)}));
  const far = bug.order.length;
  box.innerHTML = `<canvas id="strip" height="56" role="img" aria-label="Where in guest memory the pages lie that differ"></canvas>
    <p class="note">Guest physical memory, 0 to 512 MiB. Each line is one of the ${many(far)} pages that differ in more than pointers.</p>
    <h2>Five of these words, all on one page</h2>${table(['guest physical address', 'sick point', 'healthy point'], near)}
    <p class="note">One of these five is the cause. Nothing in the values themselves says which.</p>`;
  const canvas = $('strip'), ratio = devicePixelRatio || 1, pen = canvas.getContext('2d');
  canvas.width = canvas.clientWidth * ratio;
  canvas.height = 56 * ratio;
  pen.fillStyle = getComputedStyle(canvas).color;
  for (const [page] of bug.order) pen.fillRect(Math.floor(page / bug.memory_pages * canvas.width), 0, Math.max(1, ratio), canvas.height);
}

async function search(box, mine) {
  box.innerHTML = `<p class="big"><strong id="tried">0</strong> copies <span class="key"><i class="s"></i> sick <i class="h"></i> healthy <i class="v"></i> void</span></p>
    <div class="blocks" id="blocks" aria-hidden="true">${Array.from({length: blocks}, (_, n) => `<i>${n}</i>`).join('')}</div>
    <p class="note">${blocks} blocks of ${TILE} pages. Played faster than it ran: the whole run, with the proof and all checks, took ${many(bug.run.seconds)} s.</p>
    <pre id="log" tabindex="0" aria-label="Log of the search"></pre>`;
  const cells = $('blocks').children, log = text => { $('log').textContent += text + '\n'; $('log').scrollTop = $('log').scrollHeight; };
  for (let n = 0; n < bug.search.length; n++) {
    const [block, came, words] = bug.search[n];
    await wait(block >= 0 ? 45 : 260);
    if (mine !== turn) return;
    if (block >= 0) cells[block].className = came;
    $('tried').textContent = n + 1;
    log(`${String(n + 1).padStart(3)}  sick + ${String(words).padStart(4)} healthy ${words === 1 ? 'word ' : 'words'}  ${(block >= 0 ? `block ${block}` : 'halving').padEnd(9)}  ${NAMES[came]}`);
  }
  log(`\nfound  ${hex(bug.at)}   ${bug.sick} -> ${bug.healthy}`);
  box.insertAdjacentHTML('beforeend', `<p><b>One word is left</b> after ${bug.search.length} copies, ${died} of them void. Copy ${first + 1} was the first to answer as healthy, with ${cured[2]} words of block ${cured[0]} swapped.</p>`);
}

function proof(box) {
  const row = (what, which, good) => {
    const came = bug.proof[which], right = came.filter(one => one === good).length;
    return {cells: [what, came.map(one => `<i class="${one}">${NAMES[one]}</i>`).join(' '), `${right} of ${came.length}`]};
  };
  box.innerHTML = table(['copy', 'health check', 'as it must be'], [
    row(`sick point + ${code(bug.healthy)}`, 'cure', 'h'), row(`healthy point + ${code(bug.sick)}`, 'reverse', 's'), row('sick point + one other word', 'random', 's')])
    + `<p class="note">The word: ${code(hex(bug.at))}, ${code(bug.name)}</p>`;
}

function heal(box) {
  const same = (what, one, other) => ({cells: [what, code(one), code(other)]});
  box.innerHTML = `<div id="result" hidden>
    <p class="big"><strong>${many(answer.held_us)} µs</strong> paused, healed at the first try</p>
    ${table(['', 'before', 'after'], [{mark: true, cells: ['new connections', before.health, after.health]},
      same('client A, connected since before the bug', ...Object.values(kept['the client connected since before the bug gets'])),
      same('processes and their PIDs', before.programs, after.programs), same('start of the machine', before.start_id, after.start_id),
      same('values stored in Redis after the healthy point', ...Object.values(kept['values stored after the healthy point, and there']).map(one => `${one} of 20`))])}
    <p>The same PIDs and the same start: <b>nothing was restarted, and client A kept its connection</b>. On new servers this was found, proved and healed on 10 of 10, with 100 heals of the running machine on each (<a href="https://github.com/koushikch17/splinter/actions/runs/53213161486">run 53213161486</a>).</p></div>`;
  if (healed) $('result').hidden = false;
}

function scene() {
  document.body.className = healed ? 'well' : 'sick';
  $('new-dot').className = healed ? 'ok' : 'no';
  $('new-text').textContent = healed ? 'new connections, accepted' : 'new connections, refused';
  $('count').textContent = '0x' + (healed ? bug.healthy : bug.sick);
}

function go(to) {
  at = to;
  turn++;
  if (at < STEPS.length - 1) healed = false;
  const step = STEPS[at], last = at === STEPS.length - 1;
  $('steps').innerHTML = STEPS.map((one, n) => `<button ${n === at ? 'aria-current="step"' : ''} data-step="${n}">${n + 1}. ${one.name}</button>`).join('');
  $('title').textContent = step.title;
  $('text').innerHTML = step.text;
  $('how').innerHTML = step.how;
  $('show').innerHTML = '';
  step.show?.($('show'), turn);
  $('back').hidden = at === 0;
  $('next').textContent = last ? (healed ? 'Play it again' : 'Run the heal') : `Next: ${STEPS[at + 1].title.toLowerCase()}`;
  scene();
}

$('run').textContent = `Recorded on virtax ${bug.run.virtax.slice(0, 7)}, kernel ${bug.run.kernel}, ${bug.run.day}`;
$('steps').onclick = event => { const to = event.target.dataset.step; if (to) go(Number(to)); };
$('back').onclick = () => go(at - 1);
$('next').onclick = () => {
  if (at < STEPS.length - 1) { go(at + 1); scrollTo({top: 0}); } else if (healed) go(0);
  else { healed = true; go(at); }
};
go(0);
