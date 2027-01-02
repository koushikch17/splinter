// The page: a running machine with visitors, and copies of it that look for the number that keeps it broken.
import {Machine} from './machine.mjs';
import {differing, pagesOf, search, proof} from './search.mjs';
import {Dots} from './dots.mjs';

const $ = id => document.getElementById(id), wait = ms => new Promise(done => setTimeout(done, ms));
const show = (...ids) => ids.forEach(id => { $(id).hidden = false; }), hide = (...ids) => ids.forEach(id => { $(id).hidden = true; });
const hex = value => '0x' + value.toString(16).padStart(8, '0');
const many = value => value.toLocaleString('en');
const COPIES = Math.max(1, Math.min(3, (navigator.hardwareConcurrency || 2) - 1));
// Envoy's mistake: visitors who come while the limit is off are not counted, but are taken off the count when they go.
const ENVOY = ['do door.limited = false', 'come w', 'come x', 'come y', 'come z', 'do door.limited = true', 'go w', 'go x', 'go y', 'go z'];
let files, live, healthy, sick, lists, found, dots, workers = [], turn = Promise.resolve();
let walking = false, patience = 5000, visitor = 0, away = 0, started = 0, copies = 0, failure = null, prepared = null, before = '0';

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
};

async function load(name) {
  const answer = await fetch(name);
  if (!answer.ok) throw Error(`${name} did not load (${answer.status}).`);
  return answer.arrayBuffer();
}

async function boot() {
  hide('hint');
  step(0, 'The guest boots', 'This takes about ten seconds.');
  sign('Starting', 'off');
  const [wasm, bios, vga, linux, door] = await Promise.all(['v86/v86.wasm', 'v86/seabios.bin', 'v86/vgabios.bin', 'linux/linux.bin', 'door.lua'].map(load));
  files = {wasm: await WebAssembly.compile(wasm), bios, vga};
  live = new Machine({...files, linux});
  await live.start(new TextDecoder().decode(door));
  for (let n = 0; n < 2; n++) await live.health();
  healthy = await live.save();
  walking = true;
  walk();
  well();
  prepare().catch(wrong => { failure = wrong; }); // goes on while the visitor reads
}
const prepare = async () => { while (workers.length < COPIES) workers.push(await hire()); };

function well(title = 'The guest runs, and the service answers') {
  sign('Open', 'well');
  $('run').disabled = false;
  step(1, title, 'The service admits up to 5 connections and counts them in an unsigned 32-bit field. Trigger the mistake of Envoy issue 50320: four connections come while the limit is switched off, so they are not counted, but the count is still decremented when they close.', 'Trigger the underflow', () => broken(ENVOY));
}

// Each visitor asks the program in the machine, and does what it answers.
async function walk() {
  for (;;) {
    await wait(600);
    if (!walking || document.hidden) continue;
    const dot = document.createElement('b'), name = 'v' + visitor++;
    dot.style.setProperty('--tall', 0.85 + visitor * 7 % 10 / 30);
    $('visitors').append(dot);
    setTimeout(() => dot.remove(), 6000);
    await wait(1300);
    const came = await alone(async () => {
      const answer = walking ? await live.ask('come ' + name) : null;
      if (walking && answer !== 'no') await live.ask('go ' + name); // also when its answer got lost
      return answer;
    }).catch(() => null);
    const inside = /^in (\d+)$/.exec(came || '');
    dot.className = inside ? 'in' : came === 'no' ? 'out' : '';
    if (inside) $('served').textContent = many(+inside[1]); else if (came === 'no') $('away').textContent = many(++away);
  }
}

async function broken(lines) {
  $('run').disabled = true;
  step(1, 'Triggering the fault', '');
  await alone(async () => {
    healthy = await live.save(); // just before, so that little else changes until it is broken
    before = $('served').textContent;
    const answers = [];
    for (const line of lines) { answers.push(await live.ask(line)); if (answers.at(-1) === null) break; }
    const wrong = answers.find(one => one === null || one.startsWith('error'));
    if (wrong) { well('Lua did not accept that'); $('text').textContent = wrong.replace(/^error /, 'It says: '); return; }
    const how = wrong === null ? 'void' : await live.health();
    if (how === 'healthy') return well('That did no harm: the service still admits connections');
    sign(how === 'sick' ? 'Nobody gets in' : 'Out of order', 'sick');
    if (how === 'void') { walking = false; return step(0, 'The service gives no valid answer any more', 'This page only searches for faults in which the process still answers yes or no.', 'Start over', reset); }
    sick = await live.save();
    lists = differing(healthy.memory, sick.memory);
    prepared = tryOut();
    prepared.catch(() => {}); // look() hears of it
    step(2, 'Every connection is refused', `The process still runs and logs no error. The guest was captured just before the fault and again now. Pointers left out, ${many(lists.at.length)} words of 4 bytes differ on ${pagesOf(lists.at).length} pages. A few of them:`, 'Search for the cause', look);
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
  $('puzzle').textContent = 'Most of these are normal work of the kernel and the process. The values do not say which one is the cause, so the search tries them in copies.';
  show('examples');
}

async function hire() {
  const worker = new Worker('copy.mjs', {type: 'module'});
  await new Promise((done, failed) => {
    worker.onmessage = done;
    worker.onerror = event => failed(Error(event.message || 'A copy could not be started.'));
    worker.postMessage({files});
  });
  return worker;
}
const teach = worker => worker.postMessage({states: {healthy: healthy.state, sick: sick.state}, lists});

// Starts one copy in a worker that is free. A worker that fails or says nothing for too long is replaced.
async function trial(words, base) {
  const worker = workers.pop();
  const answer = await new Promise(done => {
    const late = setTimeout(() => done(null), 4000 + 2 * patience);
    worker.onmessage = ({data}) => { clearTimeout(late); done(data); };
    worker.onerror = event => { event.preventDefault(); clearTimeout(late); done(null); };
    worker.postMessage({words, base, patience});
  });
  copies++;
  if (answer) workers.push(worker);
  else { worker.terminate(); const next = await hire(); teach(next); workers.push(next); }
  return answer || {came: 'void', took: 0};
}

// Copies with nothing changed must do as the saved machines did. The first copy of each worker is slow. How long the
// slowest of the next ones takes says how long to wait for an answer in the search. This goes on while the visitor reads.
async function tryOut() {
  while (workers.length < COPIES) { if (failure) throw failure; await wait(50); }
  workers.forEach(teach);
  patience = 8000;
  let slowest = 0;
  for (const warm of [false, true]) {
    const bases = ['healthy', 'sick', 'healthy', 'sick', 'healthy', 'sick'], came = [];
    await Promise.all(Array.from({length: COPIES}, async () => {
      for (let base; (base = bases.pop());) came.push({base, ...await trial([], base)});
    }));
    if (came.some(one => one.came !== one.base)) return false;
    if (warm) slowest = Math.max(...came.map(one => one.took));
  }
  patience = Math.min(5000, Math.max(400, 6 * slowest));
  return true;
}

async function searched(words) {
  dots.set(words, 'testing');
  const {came} = await trial(words, 'sick');
  dots.set(words.filter(n => dots.state[n] === 'testing'), 'left');
  $('copies').textContent = `${copies} copies in ${((performance.now() - started) / 1000).toFixed(0)} seconds`;
  return came;
}

function left(what, words) {
  if (what === 'cleared') dots.set(words, 'cleared'); else dots.only(words);
  $('left').textContent = many(dots.left);
}

async function look() {
  step(3, 'Searching with mixed copies', `Each copy restores the sick snapshot, with the healthy values of one page written in before it runs, and answers the health check. ${COPIES} run at a time. Once a page cures, it is halved until one word is left.`);
  hide('examples');
  show('hunt');
  $('left').textContent = many(lists.at.length);
  $('left-text').textContent = 'words not ruled out';
  $('copies').textContent = 'Getting ready';
  dots = new Dots($('dots'), lists.at.length);
  $('each').textContent = dots.each === 1 ? 'Each dot is one word.' : `Each dot stands for ${dots.each} words.`;
  if (!await prepared) return step(0, 'The controls failed', 'A copy with nothing changed did not answer as its snapshot should, so a search would prove nothing. This computer may be too slow.', 'Start over', reset);
  started = performance.now();
  copies = 0;
  found = await search(lists.at, searched, COPIES, 400, left);
  if (!found) return step(0, 'Not found', 'This short search does not find every fault. Nothing was written into the running guest.', 'Start over', reset);
  dots.found(found);
  $('left').textContent = many(found.length);
  $('left-text').textContent = found.length === 1 ? 'word left' : 'words left';
  const one = found.length === 1;
  step(3, one ? 'One word is left' : `${found.length} words are left`, `${found.map(n => `${hex(lists.at[n])}: ${hex(lists.healthy[n])} in the healthy snapshot, ${hex(lists.sick[n])} in the sick one. `).join('')}One cure could be luck, so it is proved in both directions before the running guest is touched.`, 'Prove it', certain);
}

// The test in both directions, and what was found.
async function certain() {
  hide('hunt');
  step(3, 'Proving it in both directions', 'The healthy value must cure every copy of the sick snapshot, and the sick value must break every copy of the healthy one.');
  $('cures').textContent = $('breaks').textContent = '';
  show('sure');
  const sure = await proof(found, async (words, base) => {
    const {came} = await trial(words, base), mark = document.createElement('em');
    mark.className = came;
    mark.textContent = {healthy: 'healthy', sick: 'sick', void: 'void'}[came];
    $(base === 'sick' ? 'cures' : 'breaks').append(mark);
    return came;
  }, COPIES);
  $('facts').textContent = `The last search: ${copies} copies in ${((performance.now() - started) / 1000).toFixed(0)} seconds. Found at ${found.map(n => '0x' + lists.at[n].toString(16)).join(', ')} in the memory of the machine.`;
  if (!sure.holds) return step(0, 'Refused: the proof does not hold', `The healthy value cured ${sure.cures} of ${sure.times} sick copies, and the sick one broke ${sure.breaks} of ${sure.times} healthy ones. Nothing is written into the running guest.`, 'Start over', reset);
  const count = await alone(() => live.ask('count')), one = found.length === 1, now = lists.sick[found[0]];
  const limit = one && now > 5 && String(now) === count ? `It holds the same value as the connection count of the service: ${many(now)}, where 5 is the limit.` : 'It cured every sick copy, and broke every healthy one.';
  const wrapped = one && now === 0xfffffffc ? ' Four decrements without an increment: 0 - 4 wraps to 2^32 - 4.' : '';
  $('now').textContent = found.map(n => hex(lists.sick[n])).join(', ');
  $('old').textContent = found.map(n => hex(lists.healthy[n])).join(', ');
  show('pair');
  step(4, one ? 'Proved: this word is the cause' : 'Proved: these words are the cause', limit + wrapped, 'Heal the running guest', write);
}

async function write() {
  await alone(async () => {
    const start = performance.now(), same = await live.still(() => {
      if (!found.every(n => live.read(lists.at[n]) === lists.sick[n])) return false;
      live.write(found.map(n => [lists.at[n], lists.healthy[n]]));
      return true;
    });
    const held = performance.now() - start;
    if (!same) return step(0, 'The word has changed in the meantime', 'So nothing was written into the running guest.', 'Start over', reset);
    if (await live.health() !== 'healthy') return step(0, 'The service is still sick', 'The word was written, but connections are still refused.', 'Start over', reset);
    hide('sure', 'pair');
    show('end');
    sign('Open again', 'well');
    step(4, 'Healed while it runs', `The guest was paused for ${held.toFixed(1)} ms: compare, write, go on. ${found.length === 1 ? 'One word' : `${found.length} words`} of ${many(lists.at.length)} was written. The process was not restarted${$('served').textContent === '0' ? '' : `, and its counter of admitted connections goes on from ${$('served').textContent}`}.`, 'Start over', reset);
  });
}

async function reset() {
  walking = false;
  await alone(async () => {
    if (live.broken) { live.v86.destroy().catch(() => {}); live = new Machine(files); }
    await live.become(healthy.state, []);
    if (await live.health(5000) !== 'healthy') throw Error('The server did not come back.');
  });
  away = 0;
  $('served').textContent = before;
  $('away').textContent = '0';
  hide('examples', 'hunt', 'sure', 'pair', 'end');
  walking = true;
  well();
}

$('next').onclick = safely(boot);
$('own').onsubmit = event => { event.preventDefault(); safely(broken)(['do ' + $('line').value.replace(/[^ -~]/g, ' ')]); };
