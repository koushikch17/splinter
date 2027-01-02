// The page: a running machine with visitors, and copies of it that look for the number that keeps it broken.
import {Machine} from './machine.mjs';
import {differing, search, proof} from './search.mjs';
import {Dots} from './dots.mjs';

const $ = id => document.getElementById(id), wait = ms => new Promise(done => setTimeout(done, ms));
const show = (...ids) => ids.forEach(id => { $(id).hidden = false; }), hide = (...ids) => ids.forEach(id => { $(id).hidden = true; });
const many = value => value.toLocaleString('en');
const COPIES = Math.max(1, Math.min(3, (navigator.hardwareConcurrency || 2) - 1));
// Envoy's mistake: visitors who come while the limit is off are not counted, but are taken off the count when they go.
const ENVOY = ['do door.limited = false', 'come w', 'come x', 'come y', 'come z', 'do door.limited = true', 'go w', 'go x', 'go y', 'go z'];
let files, live, healthy, sick, lists, found, dots, workers = [], turn = Promise.resolve();
let walking = false, patience = 5000, visitor = 0, away = 0, started = 0, copies = 0, failure = null, prepared = null;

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
  step(0, 'Linux is starting.', 'This takes about ten seconds.');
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

function well(title = 'The server works. Visitors get in.') {
  sign('Open', 'well');
  $('run').disabled = false;
  step(1, title, 'It lets in up to 5 visitors at a time, so it keeps count of who is inside. Now give it a real bug, from a program called Envoy: some visitors are never counted when they come in, but are still taken off the count when they leave.', 'Break the server', () => broken(ENVOY));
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
  step(1, 'Breaking the server.', '');
  await alone(async () => {
    const answers = [];
    for (const line of lines) { answers.push(await live.ask(line)); if (answers.at(-1) === null) break; }
    const wrong = answers.find(one => one === null || one.startsWith('error'));
    if (wrong) { well('The server did not understand that.'); $('text').textContent = wrong.replace(/^error /, 'It says: '); return; }
    const how = wrong === null ? 'void' : await live.health();
    if (how === 'healthy') return well('That did no harm. Visitors still get in.');
    sign(how === 'sick' ? 'Nobody gets in' : 'Out of order', 'sick');
    if (how === 'void') { walking = false; return step(0, 'That was too much. The server gives no sensible answer any more.', 'This page can only repair a server that still says yes or no to visitors.', 'Start over', reset); }
    sick = await live.save();
    lists = differing(healthy.memory, sick.memory);
    prepared = tryOut();
    prepared.catch(() => {}); // look() hears of it
    step(2, 'Now everyone is turned away.', `Yet the program still runs, and shows no error. The usual way out is a restart, but then a program forgets what it had in memory. Since it last worked, ${many(lists.at.length)} numbers in its memory have changed. Is one of them to blame?`, 'Find the wrong number', look);
  });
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
  $('copies').textContent = `${copies} copies of the server tested in ${((performance.now() - started) / 1000).toFixed(0)} seconds`;
  return came;
}

function left(what, words) {
  if (what === 'cleared') dots.set(words, 'cleared'); else dots.only(words);
  $('left').textContent = many(dots.left);
}

async function look() {
  step(3, 'Looking for the wrong number.', 'Splinter makes a copy of the broken server and puts some old numbers back. Still broken? Then it clears them. Works again? Then the wrong number is among them.');
  show('hunt');
  $('left').textContent = many(lists.at.length);
  $('left-text').textContent = 'numbers could be the wrong one';
  $('copies').textContent = 'Getting ready';
  dots = new Dots($('dots'), lists.at.length);
  if (!await prepared) return step(0, 'This computer is too slow for the search.', 'A copy with nothing changed did not do what the server did, so a search would prove nothing.', 'Start over', reset);
  started = performance.now();
  copies = 0;
  found = await search(lists.at, searched, COPIES, 400, left);
  if (!found) return step(0, 'Not found this time.', 'This short search does not find every fault. Nothing was changed in the server.', 'Start over', reset);
  dots.found(found);
  $('left').textContent = many(found.length);
  $('left-text').textContent = found.length === 1 ? 'number left' : 'numbers left';
  await certain();
}

// The test in both directions, and what was found.
async function certain() {
  step(3, 'Found one. But is it really to blame?', 'Splinter tests it in both directions before it touches the running server.');
  $('cures').textContent = $('breaks').textContent = '';
  show('sure');
  const sure = await proof(found, async (words, base) => {
    const {came} = await trial(words, base), mark = document.createElement('em');
    mark.className = came;
    mark.textContent = {healthy: 'works', sick: 'broken', void: 'crashed'}[came];
    $(base === 'sick' ? 'cures' : 'breaks').append(mark);
    return came;
  }, COPIES);
  $('facts').textContent = `The last search: ${copies} copies in ${((performance.now() - started) / 1000).toFixed(0)} seconds. Found at ${found.map(n => '0x' + lists.at[n].toString(16)).join(', ')} in the memory of the machine.`;
  if (!sure.holds) return step(0, 'Splinter is not sure, so it changes nothing.', `The old number repaired ${sure.cures} of ${sure.times} broken copies, and the wrong one broke ${sure.breaks} of ${sure.times} working ones.`, 'Start over', reset);
  await wait(1500); // time to see the one dot that is left
  const count = await alone(() => live.ask('count')), one = found.length === 1, now = lists.sick[found[0]];
  const limit = one && now > 5 && String(now) === count ? `The server thinks ${many(now)} visitors are inside. Only 5 are allowed, so it lets nobody in.` : 'It repaired every broken copy, and broke every working one.';
  const wrapped = one && now === 0xfffffffc ? ' Four visitors left who were never counted: 0 minus 4. It cannot store a number below zero, so the count jumped to the other end.' : '';
  hide('hunt');
  $('now').textContent = found.map(n => many(lists.sick[n])).join(', ');
  $('old').textContent = found.map(n => many(lists.healthy[n])).join(', ');
  show('pair');
  step(4, one ? 'This is the wrong number.' : 'These are the wrong numbers.', limit + wrapped, 'Fix it while the server runs', write);
}

async function write() {
  await alone(async () => {
    const same = await live.still(() => {
      if (!found.every(n => live.read(lists.at[n]) === lists.sick[n])) return false;
      live.write(found.map(n => [lists.at[n], lists.healthy[n]]));
      return true;
    });
    if (!same) return step(0, 'The number has changed in the meantime.', 'So nothing was written into the server.', 'Start over', reset);
    if (await live.health() !== 'healthy') return step(0, 'The server is still broken.', 'The number was put back, but visitors do not get in.', 'Start over', reset);
    hide('sure', 'pair');
    sign('Open again', 'well');
    step(4, 'Fixed. No restart.', `Visitors get in again${$('served').textContent === '0' ? '' : `, and the server still knows that it has let in ${$('served').textContent}`}. ${found.length === 1 ? 'One number was' : found.length + ' numbers were'} put back, out of ${many(lists.at.length)} that had changed.`, 'Start over', reset);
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
  $('served').textContent = $('away').textContent = '0';
  hide('hunt', 'sure', 'pair');
  walking = true;
  well();
}

$('next').onclick = safely(boot);
$('own').onsubmit = event => { event.preventDefault(); safely(broken)(['do ' + $('line').value.replace(/[^ -~]/g, ' ')]); };
