// The page: a running machine with visitors, and copies of it that look for the word that keeps it broken.
import {Machine} from './machine.mjs';
import {differing, search, proof} from './search.mjs';

const $ = id => document.getElementById(id), wait = ms => new Promise(done => setTimeout(done, ms));
const show = (...ids) => ids.forEach(id => { $(id).hidden = false; }), hide = (...ids) => ids.forEach(id => { $(id).hidden = true; });
const many = value => value.toLocaleString('en');
const COPIES = Math.max(1, Math.min(3, (navigator.hardwareConcurrency || 2) - 1));
// Envoy's mistake: visitors who come while the limit is off are not counted, but are taken off the count when they go.
const ENVOY = ['do door.limited = false', 'come w', 'come x', 'come y', 'come z', 'do door.limited = true', 'go w', 'go x', 'go y', 'go z'];
let files, live, healthy, sick, lists, found, workers = [], turn = Promise.resolve(), walking = false, patience = 5000, visitor = 0;

// One at a time talks to the running machine.
const alone = act => { const mine = turn.then(act); turn = mine.catch(() => {}); return mine; };
const sign = (text, kind) => { $('sign').textContent = text; $('server').className = 'server ' + kind; };

// One step of the story: what happened, and the one button that goes on.
function step(number, title, text, button, act) {
  $('number').textContent = number ? `Step ${number} of 4` : '';
  $('title').textContent = title;
  $('text').textContent = text;
  $('next').hidden = !button;
  $('next').textContent = button || '';
  $('next').onclick = act ? safely(act) : null;
}
const safely = act => (...given) => act(...given).catch(wrong => step(0, 'This page failed.', wrong.message, 'Load it again', async () => location.reload()));

async function load(name) {
  const answer = await fetch(name);
  if (!answer.ok) throw Error(`${name}: ${answer.status}`);
  return answer.arrayBuffer();
}

async function boot() {
  hide('hint');
  step(0, 'The server is starting.', 'This takes about ten seconds.');
  const [wasm, bios, vga, linux, door] = await Promise.all(['v86/v86.wasm', 'v86/seabios.bin', 'v86/vgabios.bin', 'linux/linux.bin', 'door.lua'].map(load));
  files = {wasm, bios, vga};
  live = new Machine({...files, linux});
  await live.start(new TextDecoder().decode(door));
  for (let n = 0; n < 3; n++) { await live.ask('come first'); await live.ask('go first'); }
  healthy = await live.save();
  walking = true;
  walk();
  well();
  for (let n = 0; n < COPIES; n++) workers.push(await hire());
}

function well() {
  sign('Working', 'healthy');
  $('run').disabled = false;
  step(1, 'The server works. Visitors get in.', 'It lets in 5 visitors at a time, so it counts how many are inside. Now give it a real bug, one that the web server Envoy had: it counts wrongly.', 'Break the server', () => broken(ENVOY));
}

// Each visitor is a real line to the program in the machine, and its real answer.
async function walk() {
  for (;;) {
    await wait(700);
    if (!walking) continue;
    const name = 'v' + visitor++, came = await alone(() => live.ask('come ' + name)).catch(() => null);
    const inside = /^in (\d+)$/.exec(came || ''), dot = document.createElement('b');
    dot.className = inside ? 'in' : 'out';
    dot.onanimationend = () => dot.remove();
    $('visitors').append(dot);
    if (inside) { $('served').textContent = `${many(+inside[1])} visitors let in so far`; await alone(() => live.ask('go ' + name)); }
  }
}

async function broken(lines) {
  $('run').disabled = true;
  step(1, 'Breaking the server.', '');
  await alone(async () => {
    const answers = [];
    for (const line of lines) answers.push(await live.ask(line));
    const wrong = answers.find(one => one === null || one.startsWith('error'));
    if (wrong) { well(); $('title').textContent = 'The server did not understand that.'; $('text').textContent = wrong; return; }
    sick = await live.save();
    const how = wrong === null ? 'void' : await live.health();
    if (how === 'healthy') { well(); $('title').textContent = 'That did no harm. Visitors still get in.'; return; }
    sign(how === 'sick' ? 'Nobody gets in' : 'No answer', 'sick');
    if (how === 'void') return step(0, 'The server does not answer at all any more.', 'This page can only repair a server that still answers.', 'Start over', reset);
    lists = differing(healthy.memory, sick.memory);
    step(2, 'Now everyone is turned away.', `The program still runs and shows no error. Most people would restart it, and it would forget everything. But only one number in its memory may be wrong. ${many(lists.at.length)} numbers have changed since it last worked. Which one is it?`, 'Find the wrong number', look);
  });
}

function hire() {
  return new Promise((done, failed) => {
    const worker = new Worker('copy.mjs', {type: 'module'});
    worker.onmessage = () => done(worker);
    worker.onerror = event => failed(Error(event.message));
    worker.postMessage({files});
  });
}
const teach = worker => worker.postMessage({states: {healthy: healthy.state, sick: sick.state}, lists});

// Starts one copy in a worker that is free. A worker that fails or says nothing for too long is replaced.
async function trial(words, base, seen = true) {
  const worker = workers.pop();
  const came = await new Promise(done => {
    const late = setTimeout(() => done(null), 3000 + 6 * patience);
    worker.onmessage = ({data}) => { clearTimeout(late); done(data); };
    worker.onerror = event => { event.preventDefault(); clearTimeout(late); done(null); };
    worker.postMessage({words, base, patience});
  });
  if (came) workers.push(worker);
  else { worker.terminate(); const next = await hire(); teach(next); workers.push(next); }
  if (!seen) return came || 'void';
  const dot = document.createElement('i');
  dot.className = came || 'void';
  $('field').append(dot);
  return came || 'void';
}

// Copies with nothing changed must do as the saved machines did. How long the slowest takes says how long to wait for the others.
async function tryOut() {
  patience = 5000;
  let slowest = 0;
  for (const base of ['healthy', 'sick', 'healthy', 'sick']) {
    const start = performance.now(), came = await trial([], base, false);
    if (came !== base) return false;
    slowest = Math.max(slowest, performance.now() - start);
  }
  patience = Math.min(5000, Math.max(600, 3 * slowest));
  return true;
}

async function look() {
  step(3, 'Looking for the wrong number.', 'Each mark below is a copy of the whole server. In each copy we put some of the old numbers back. If that copy works again, the wrong number was one of them.');
  const suspects = left => { $('left').textContent = many(left); };
  suspects(lists.at.length);
  show('suspects', 'legend', 'field');
  while (workers.length < COPIES) await wait(50);
  workers.forEach(teach);
  if (!await tryOut()) return step(0, 'This computer is too slow for the search.', 'A copy with nothing changed did not do what the server did.', 'Start over', reset);
  const start = performance.now();
  found = await search(lists.at, trial, COPIES, 400, suspects);
  if (!found) return step(0, 'Not found this time.', 'This short search does not find every fault. The server is still broken, and nothing was changed in it.', 'Start over', reset);
  suspects(found.length);
  $('title').textContent = 'Found one. Is it really the cause?';
  $('text').textContent = 'We put the old number into 8 broken copies: they should all work again. We put the wrong number into 8 working copies: they should all break.';
  const sure = await proof(found, trial, COPIES), copies = $('field').children.length;
  $('facts').textContent = `The last search: ${copies} copies in ${((performance.now() - start) / 1000).toFixed(0)} seconds. Found at ${found.map(n => '0x' + lists.at[n].toString(16)).join(', ')} in memory.`;
  if (!sure.holds) return step(0, 'We are not sure, so we change nothing.', `The old number repaired ${sure.cures} of ${sure.times} broken copies, and the wrong one broke ${sure.breaks} of ${sure.times} working ones.`, 'Start over', reset);
  const count = await alone(() => live.ask('count')), counted = found.length === 1 && lists.sick[found[0]] === Number(count);
  const now = found.map(n => many(lists.sick[n])).join(', '), old = found.map(n => many(lists.healthy[n])).join(', ');
  hide('suspects', 'legend', 'field');
  $('word').innerHTML = `<div class="pair"><p class="sick"><span>wrong number</span><strong>${now}</strong></p><p class="healthy"><span>when it worked</span><strong>${old}</strong></p></div>`;
  step(4, found.length === 1 ? 'This is the wrong number.' : 'These are the wrong numbers.',
    (counted ? `The server thinks ${now} visitors are inside. Only 5 may be, so it lets nobody in. ` : '') + `We tested it: the old value repaired all ${sure.times} broken copies, and the wrong one broke all ${sure.times} working ones.`,
    'Fix it while the server runs', write);
}

async function write() {
  $('next').disabled = true;
  await alone(async () => {
    const same = await live.still(() => {
      if (!found.every(n => live.read(lists.at[n]) === lists.sick[n])) return false;
      live.write(found.map(n => [lists.at[n], lists.healthy[n]]));
      return true;
    });
    $('next').disabled = false;
    if (!same) return step(0, 'The number has changed in the meantime.', 'So we wrote nothing into the server.', 'Start over', reset);
    if (await live.health() !== 'healthy') return step(0, 'The server is still broken.', '', 'Start over', reset);
    sign('Working again', 'healthy');
    $('word').textContent = '';
    step(4, 'Fixed, without a restart.', 'Visitors get in again, and the server still knows how many it has let in. We changed one number and nothing else.'.replace('one number', found.length === 1 ? 'one number' : `${found.length} numbers`), 'Break it again', reset);
  });
}

async function reset() {
  await alone(async () => { await live.become(healthy.state, []); });
  $('field').textContent = $('word').textContent = '';
  hide('suspects', 'legend', 'field');
  well();
}

$('next').onclick = safely(boot);
$('own').onsubmit = event => { event.preventDefault(); safely(broken)(['do ' + $('line').value]); };
