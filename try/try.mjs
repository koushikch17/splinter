// The page: a running Linux with clients, and copies of it that look for the word that keeps it broken.
import {Machine} from './machine.mjs';
import {differing, search, proof} from './search.mjs';
import {Dots} from './dots.mjs';
import {Screen} from './screen.mjs';

const $ = id => document.getElementById(id), wait = ms => new Promise(done => setTimeout(done, ms));
const show = (...ids) => ids.forEach(id => { $(id).hidden = false; }), hide = (...ids) => ids.forEach(id => { $(id).hidden = true; });
const hex = value => '0x' + value.toString(16).padStart(8, '0');
const many = value => value.toLocaleString('en');
const took = since => { const seconds = (performance.now() - since) / 1000; return seconds < 10 ? `${seconds.toFixed(1)} seconds` : `${seconds.toFixed(0)} seconds`; };
const COPIES = Math.max(1, Math.min(3, (navigator.hardwareConcurrency || 2) - 1));
// Envoy's mistake: clients that come while the limit is off are not counted, but are taken off the count when they go.
const ENVOY = ['do door.limited = false', 'connect w', 'connect x', 'connect y', 'connect z', 'do door.limited = true', 'close w', 'close x', 'close y', 'close z'];
const MOST = 60; // seconds that a search may take
const screen = new Screen($('screen')), machine = more => new Machine({...files, ...more}, letter => screen.hear(letter), line => screen.sent(line));
let files, live, clean, healthy, sick, lists, found, dots, workers = [], turn = Promise.resolve();
let walking = false, patience = 5000, visitor = 0, away = 0, started = 0, copies = 0, failure = null, prepared = null, let_in = 0, envoy = false, trace = [];

// One at a time talks to the running machine.
const alone = act => { const mine = turn.then(act); turn = mine.catch(() => {}); return mine; };
const sign = (text, kind) => { $('sign').textContent = text; document.body.className = kind; };
addEventListener('error', () => { if (live) live.broken = 'the emulator failed'; });

// One step of the story: what happened, and the one button that goes on.
function step(number, title, text, button, act) {
  $('number').textContent = number ? `Step ${number} of 4` : '';
  $('title').textContent = title;
  $('text').textContent = text;
  $('next').hidden = !button;
  $('next').textContent = button || '';
  $('next').onclick = act ? safely(act) : null;
}
const safely = act => async (...given) => {
  $('next').disabled = true;
  try { await act(...given); } catch (wrong) { step(0, 'This page failed.', wrong.message, 'Load it again', async () => location.reload()); }
  $('next').disabled = false;
  if (document.activeElement === document.body) $('next').focus({preventScroll: true}); // so that Space goes on
};

async function load(name) {
  const answer = await fetch(name);
  if (!answer.ok) throw Error(`${name} did not load (${answer.status}).`);
  return answer.arrayBuffer();
}

async function boot() {
  hide('hint');
  step(0, 'Linux is starting', 'This takes 10 to 20 seconds.');
  sign('Starting', 'off');
  $('screen').textContent = '';
  screen.add('Loading Linux');
  const [wasm, bios, vga, linux, door] = await Promise.all(['v86/v86.wasm', 'v86/seabios.bin', 'v86/vgabios.bin', 'linux/linux.bin', 'door.lua'].map(load));
  files = {wasm: await WebAssembly.compile(wasm), bios, vga};
  live = machine({linux});
  await live.start(new TextDecoder().decode(door));
  for (let n = 0; n < 2; n++) await live.health();
  clean = await live.save();
  walking = true;
  walk();
  well();
  prepare().catch(wrong => { failure = wrong; }); // goes on while the visitor reads
}
const prepare = async () => { while (workers.length < COPIES) workers.push(await hire()); };

const CHECKED = 'The check: one client gets in, then five at once, the sixth is turned away, and one gets in again when they have gone.';
function well(title = 'Linux runs, and its server accepts clients', text = '') {
  sign('Open', 'well');
  $('run').disabled = false;
  step(1, title, text || 'The server lets in at most 5 clients at a time, so it counts them. Break it with the mistake of Envoy issue 50320, which spoils one number in memory.', 'Break it', () => broken(ENVOY));
}

// Clients come one after another, and each does what the server answers.
async function walk() {
  for (;;) {
    await wait(600);
    if (!walking || document.hidden) continue;
    const dot = document.createElement('b'), name = 'client' + ++visitor;
    dot.style.setProperty('--tall', 0.85 + visitor * 7 % 10 / 30);
    $('visitors').append(dot);
    setTimeout(() => dot.remove(), 6000);
    await wait(1300);
    const answer = await alone(async () => {
      const said = walking ? await live.ask('connect ' + name) : null;
      if (walking && said !== 'refused') await live.ask('close ' + name); // also when its answer got lost
      return said;
    }).catch(() => null);
    const inside = /^accepted (\d+)$/.exec(answer || '');
    dot.className = inside ? 'in' : answer === 'refused' ? 'out' : '';
    if (inside) $('served').textContent = many(++let_in); else if (answer === 'refused') $('away').textContent = many(++away);
  }
}

// What a fault did, in words. Each of them was seen just now.
async function harm() {
  const some = /^(\d) of 5$/.exec(live.symptom);
  if (live.symptom === 'no limit') return ['The limit is gone: a sixth client gets in', 'No limit'];
  if (some) return [`Only ${some[1]} of 5 clients get in at a time`, 'Too few get in'];
  return await live.refusesAll() ? ['Every client is refused', 'Nobody gets in'] : ['Some clients are refused, though there is room', 'Not for all'];
}

async function broken(lines) {
  $('run').disabled = true;
  envoy = lines === ENVOY;
  step(1, 'Breaking it', '');
  await alone(async () => {
    healthy = await live.save(); // just before, so that little else changes until it is broken
    let wrong = '', lost = false;
    for (const line of lines) {
      const answer = await live.ask(line, 15000);
      if (answer === null) { lost = true; break; }
      if (answer.startsWith('error')) wrong = `Lua says: ${answer.slice(6)}. `;
    }
    const how = lost ? 'void' : await live.health(); // also after an error: a part of the line may have run
    if (how === 'healthy') return well(wrong ? 'Lua reports an error, and the server still works' : 'That did no harm that our check can see', wrong + CHECKED);
    if (how === 'void') {
      walking = false;
      sign('Out of order', 'sick');
      return step(0, 'The server gives no valid answer any more', `${wrong}This page only searches for faults in which the server still answers, but wrongly. Nothing was repaired.`, 'Start over', reset);
    }
    const [title, short] = await harm();
    sign(short, 'sick');
    sick = await live.save();
    lists = differing(healthy.memory, sick.memory);
    prepared = tryOut();
    prepared.catch(() => {}); // look() hears of it
    step(2, title, `${wrong || 'The server still runs and reports no error. '}Since just before it broke, ${many(lists.at.length)} words of memory have changed, pointers left out. Which one is wrong? A few of them:`, 'Find the wrong word', look);
    examples();
  });
}

// A few of the numbers that changed, spread over the whole memory. Which one is wrong is not known here.
function examples() {
  const count = Math.min(5, lists.at.length), rows = [];
  for (let n = 0; n < count; n++) {
    const one = Math.floor((n + 0.5) * lists.at.length / count);
    rows.push(`<tr>${[lists.at, lists.healthy, lists.sick].map(values => `<td>${hex(values[one])}</td>`).join('')}</tr>`);
  }
  $('rows').innerHTML = rows.join('');
  $('puzzle').textContent = 'Most of these changes are normal. Nobody tells the search which one is not.';
  show('examples');
}

async function hire() {
  const worker = new Worker('copy.mjs', {type: 'module'});
  await new Promise((done, failed) => {
    worker.onmessage = done;
    worker.onerror = event => failed(Error(event.message || 'A copy could not be started.'));
    worker.postMessage({files});
    setTimeout(() => failed(Error('A copy could not be started in 60 seconds.')), 60000);
  });
  return worker;
}
const teach = worker => worker.postMessage({states: {healthy: healthy.state, sick: sick.state}, lists});

// Starts one copy in a worker that is free. A worker that fails or says nothing for too long is replaced.
async function trial(words, base) {
  const worker = workers.pop();
  const answer = await new Promise(done => {
    const late = setTimeout(() => done(null), 10000 + 4 * patience);
    worker.onmessage = ({data}) => { clearTimeout(late); done(data); };
    worker.onerror = event => { event.preventDefault(); clearTimeout(late); done(null); };
    worker.postMessage({words, base, patience});
  });
  copies++;
  if (answer) workers.push(worker);
  else { worker.terminate(); workers.push(await replaced()); }
  return answer || {came: 'void', took: 0};
}

// The first copy of a new worker is slow, so it is not one that counts.
async function replaced() {
  const worker = await hire();
  teach(worker);
  await new Promise(done => { worker.onmessage = worker.onerror = done; setTimeout(done, 15000); worker.postMessage({words: [], base: 'healthy', patience: 5000}); });
  return worker;
}

// Copies with nothing changed must do as the saved machines did. The first copy of each worker is slow. How long the
// slowest of the next ones takes says how long to wait for an answer in the search. This goes on while the visitor reads.
async function tryOut() {
  while (workers.length < COPIES) { if (failure) throw failure; await wait(50); }
  workers.forEach(teach);
  patience = 5000;
  let slowest = 0;
  for (const warm of [false, true]) {
    const bases = ['healthy', 'sick', 'healthy', 'sick', 'healthy', 'sick'], came = [];
    await Promise.all(Array.from({length: COPIES}, async () => {
      for (let base; (base = bases.pop());) came.push({base, ...await trial([], base)});
    }));
    if (came.some(one => one.came !== one.base)) return false;
    if (warm) slowest = Math.max(...came.map(one => one.took));
  }
  patience = Math.min(3000, Math.max(1000, 8 * slowest));
  return true;
}

// What the picture of the search shows, kept so that it can be shown again.
function draw(what, words) { trace.push([what, words]); paint(what, words); }
function paint(what, words) {
  if (what === 'only') dots.only(words); else dots.set(what === 'left' ? words.filter(n => dots.state[n] === 'testing') : words, what);
  $('left').textContent = many(dots.left);
}

async function searched(words) {
  draw('testing', words);
  const {came, symptom} = await trial(words, 'sick');
  draw('left', words);
  $('copies').textContent = `${copies} copies in ${took(started)}`;
  return came === 'sick' && symptom !== live.symptom ? 'other' : came;
}

const left = (what, words) => draw(what === 'cleared' ? 'cleared' : 'only', words);

// A fast search is over before anybody has seen it. So the same steps are shown once more, slower, and it says so.
async function again(real) {
  let skip = false;
  step(3, 'Found. The same search, slowed down', `It really took ${real}. Each copy got some of the old values back, and the cure was in the copy that worked again.`, 'Skip', null);
  $('next').onclick = () => { skip = true; };
  $('next').disabled = false;
  dots = new Dots($('dots'), lists.at.length);
  for (const [what, words] of trace) {
    if (skip) return;
    paint(what, words);
    await wait(Math.min(160, 7000 / trace.length));
  }
}

async function look() {
  step(3, 'Searching in copies of this Linux', `Each copy gets some of the old values back. When a copy works again, the cure is among them. ${COPIES} ${COPIES === 1 ? 'copy runs' : 'copies run'} at a time, mostly for a few seconds, and for ${MOST} at most.`);
  hide('examples');
  show('hunt');
  $('left').textContent = many(lists.at.length);
  $('left-text').textContent = 'words still in question';
  $('copies').textContent = 'Getting ready';
  dots = new Dots($('dots'), lists.at.length);
  $('each').textContent = dots.each === 1 ? 'Each dot is one word.' : `Each dot stands for ${dots.each} words.`;
  if (!await prepared) return step(0, 'The controls failed', 'A copy with nothing changed did not answer as its snapshot should, so a search would prove nothing. This computer may be too slow.', 'Start over', reset);
  started = performance.now();
  copies = 0;
  trace = [];
  let stopped = false;
  const late = () => performance.now() - started > MOST * 1000;
  Object.assign($('next'), {hidden: false, disabled: false, textContent: 'Stop', onclick: () => { stopped = true; $('next').disabled = true; }});
  found = await search(lists.at, searched, COPIES, () => stopped || late(), left);
  if (!found) {
    const why = stopped ? 'You stopped the search.' : late() ? `The search ended after ${MOST} seconds.` : 'No group of old values made a copy work again.';
    return step(0, stopped ? 'Stopped' : 'Not found', `${why} ${copies} copies were tried. This short search does not find every fault. Nothing was written into the running Linux.`, 'Start over', reset);
  }
  if (performance.now() - started < 6000 && !matchMedia('(prefers-reduced-motion: reduce)').matches) await again(took(started));
  dots.found(found);
  $('left').textContent = many(found.length);
  $('left-text').textContent = found.length === 1 ? 'word left' : 'words left';
  const one = found.length === 1;
  step(3, one ? 'One word is left' : `${found.length} words are left`, `${found.map(n => `It was ${hex(lists.healthy[n])}, and is ${hex(lists.sick[n])} now. `).join('')}One cure could be luck, so it is proved before the running Linux is touched.`, 'Prove it', certain);
}

// The test in both directions, and what was found.
async function certain() {
  hide('hunt');
  step(3, 'Proving it in both directions', 'The old value must cure every broken copy. The wrong value must break every healthy copy.');
  $('cures').textContent = $('breaks').textContent = '';
  show('sure');
  patience = 5000; // here a slow copy must not count as one that failed
  const sure = await proof(found, async (words, base) => {
    const {came} = await trial(words, base), mark = document.createElement('em');
    mark.className = came;
    mark.textContent = {healthy: 'works', sick: 'refuses', void: 'no answer'}[came];
    $(base === 'sick' ? 'cures' : 'breaks').append(mark);
    return came;
  }, COPIES);
  $('facts').textContent = `The last search: ${copies} copies. Found at ${found.map(n => '0x' + lists.at[n].toString(16)).join(', ')} in the memory of the machine.`;
  if (!sure.holds) return step(0, 'Refused: the proof does not hold', `The old value cured ${sure.cures} of ${sure.times} broken copies, and the wrong one broke ${sure.breaks} of ${sure.times} healthy ones. Nothing is written into the running Linux.`, 'Start over', reset);
  const [count, most] = await alone(async () => [await live.ask('count'), await live.ask('limit')]), one = found.length === 1, now = lists.sick[found[0]];
  const limit = one && String(now) === count && /^\d+$/.test(most || '') && now >= +most ? `The server\u2019s count of clients has the same value: ${many(now)}, and its limit is ${many(+most)}. So it thinks it is full.` : 'The old value cured every broken copy, and the wrong one broke every healthy copy.';
  const wrapped = envoy && one && now === 0xfffffffc ? ' Four clients left that were never counted, and 0 - 4 wraps to the top.' : '';
  $('now').textContent = found.map(n => hex(lists.sick[n])).join(', ');
  $('old').textContent = found.map(n => hex(lists.healthy[n])).join(', ');
  show('pair');
  step(4, one ? 'Proved: this word is the cause' : 'Proved: these words are the cause', limit + wrapped, 'Fix the running Linux', write);
}

async function write() {
  await alone(async () => {
    const start = performance.now(), same = await live.still(() => {
      if (!found.every(n => live.read(lists.at[n]) === lists.sick[n])) return false;
      live.write(found.map(n => [lists.at[n], lists.healthy[n]]));
      return true;
    });
    const held = performance.now() - start;
    if (!same) return step(0, 'The word has changed in the meantime', 'So nothing was written into the running Linux.', 'Start over', reset);
    const after = await live.health();
    if (after !== 'healthy') return step(0, 'The server is still broken', `The old value was written, but the server ${after === 'void' ? 'gives no valid answer now' : 'still does not work as it should'}. Something else is wrong too.`, 'Start over', reset);
    await live.ask('count');
    hide('sure', 'pair');
    show('end');
    sign('Open again', 'well');
    step(4, 'Fixed while it runs', `${found.length === 1 ? 'One word was' : `${found.length} words were`} written. Linux was paused for ${held.toFixed(1)} ms, and the server was not restarted. Then it was checked: it lets in five clients at a time, and turns the sixth away.`, 'Start over', reset);
  });
}

async function reset() {
  walking = false;
  await alone(async () => {
    if (live.broken) { live.v86.destroy().catch(() => {}); live = machine(); }
    await live.become(clean.state, []); // as it was after the start, whatever was run since
    if (await live.health(10000) !== 'healthy') throw Error('The server did not come back.');
  });
  away = let_in = 0;
  $('served').textContent = $('away').textContent = '0';
  hide('examples', 'hunt', 'sure', 'pair', 'end');
  walking = true;
  well();
}

$('next').onclick = safely(boot);
$('own').onsubmit = event => { event.preventDefault(); safely(broken)(['do ' + $('line').value.replace(/[^ -~]/g, ' ')]); };
