// The page: a running machine with visitors, and copies of it that look for the word that keeps it broken.
import {Machine} from './machine.mjs';
import {differing, pagesOf, search, proof} from './search.mjs';

const $ = id => document.getElementById(id), wait = ms => new Promise(done => setTimeout(done, ms));
const show = (...ids) => ids.forEach(id => { $(id).hidden = false; }), hide = (...ids) => ids.forEach(id => { $(id).hidden = true; });
const hex = value => '0x' + value.toString(16).padStart(8, '0');
const COPIES = Math.max(1, Math.min(3, (navigator.hardwareConcurrency || 2) - 1));
const FAULTS = {
  count: ['do door.limited = false', 'come w', 'come x', 'come y', 'come z', 'do door.limited = true', 'go w', 'go x', 'go y', 'go z'],
  limit: ['do door.limit = 0'],
};
let files, live, healthy, sick, lists, found, workers = [], turn = Promise.resolve(), walking = false, patience = 5000, visitor = 0, away = 0;

// One at a time talks to the running machine.
const alone = act => { const mine = turn.then(act); turn = mine.catch(() => {}); return mine; };
const state = (text, kind = '') => { $('state').textContent = text; $('state').className = 'state ' + kind; };

async function load(name) {
  const answer = await fetch(name);
  if (!answer.ok) throw Error(`${name}: ${answer.status}`);
  return answer.arrayBuffer();
}

async function boot() {
  $('boot').disabled = true;
  state('loading');
  const [wasm, bios, vga, linux, door] = await Promise.all(['v86/v86.wasm', 'v86/seabios.bin', 'v86/vgabios.bin', 'linux/linux.bin', 'door.lua'].map(load));
  files = {wasm, bios, vga};
  state('Linux is starting');
  live = new Machine({...files, linux});
  await live.start(new TextDecoder().decode(door));
  for (let n = 0; n < 3; n++) { await live.ask('come first'); await live.ask('go first'); }
  healthy = await live.save();
  hide('begin'); show('scene', 'break');
  state('healthy', 'healthy');
  walking = true;
  walk();
  for (let n = 0; n < COPIES; n++) workers.push(await hire());
}

// Each visitor is a real line to the program in the machine, and its real answer.
async function walk() {
  for (;;) {
    await wait(450);
    if (!walking) continue;
    const name = 'v' + visitor++, came = await alone(() => live.ask('come ' + name)).catch(() => null);
    const inside = /^in (\d+)$/.exec(came || ''), dot = document.createElement('i');
    dot.className = inside ? 'healthy' : 'sick';
    $('visitors').append(dot);
    if ($('visitors').children.length > 40) $('visitors').firstChild.remove();
    if (inside) { $('served').textContent = inside[1]; await alone(() => live.ask('go ' + name)); } else $('away').textContent = ++away;
  }
}

async function broken(lines) {
  document.querySelectorAll('#break button').forEach(one => { one.disabled = true; });
  await alone(async () => {
    const answers = [];
    for (const line of lines) answers.push(await live.ask(line));
    const wrong = answers.find(one => one === null || one.startsWith('error'));
    if (wrong !== undefined) { $('broke').textContent = wrong === null ? 'The program does not answer any more.' : `Lua says: ${wrong}`; return allow(); }
    sick = await live.save();
    const how = await live.health();
    if (how === 'healthy') { $('broke').textContent = 'Visitors still get in, so this did no harm. Try something else.'; return allow(); }
    if (how === 'void') { $('broke').textContent = 'The program does not answer any more. Go back to the healthy machine.'; return show('again'); }
    lists = differing(healthy.memory, sick.memory);
    $('broke').textContent = 'Broken. The program still runs and still answers, but it lets nobody in.';
    $('differ').textContent = `The machine was saved while it was well, and again now. ${lists.at.length.toLocaleString('en')} words of 4 bytes differ, on ${pagesOf(lists.at).length} pages, addresses left out. The search is not told what you did.`;
    state('broken', 'sick');
    show('find');
    $('search').disabled = false;
  });
}
const allow = () => document.querySelectorAll('#break button').forEach(one => { one.disabled = false; });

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
  $('search').disabled = true;
  state('broken, and being searched', 'sick');
  while (workers.length < COPIES) await wait(50);
  workers.forEach(teach);
  $('progress').textContent = 'Trying two copies of each machine with nothing changed.';
  if (!await tryOut()) { $('progress').textContent = 'A copy with nothing changed does not do what the saved machine did, so a search would say nothing. This computer may be too slow.'; return show('again'); }
  const start = performance.now(), copies = () => $('field').children.length, seconds = () => ((performance.now() - start) / 1000).toFixed(0);
  found = await search(lists.at, trial, COPIES, 400, text => { $('progress').textContent = `${text}. ${copies()} copies, ${seconds()} s`; });
  if (!found) { $('progress').textContent = `Not found, after ${copies()} copies in ${seconds()} s. Our search does not find every fault, and says so.`; return show('again'); }
  $('progress').textContent = `${found.length === 1 ? 'One word is' : found.length + ' words are'} left, after ${copies()} copies in ${seconds()} s. Now the proof, both ways.`;
  const sure = await proof(found, trial, COPIES);
  const rows = found.map(n => `<tr><td>${hex(lists.at[n])}</td><td>${hex(lists.sick[n])}</td><td>${hex(lists.healthy[n])}</td></tr>`).join('');
  $('word').innerHTML = `<table><tr><th>where in memory</th><th>now</th><th>when it was well</th></tr>${rows}</table>
    <p>The healthy values cured ${sure.cures} of ${sure.times} broken copies. The broken values broke ${sure.breaks} of ${sure.times} healthy ones.</p>`;
  $('progress').textContent = `Found and tested with ${copies()} copies in ${seconds()} s.`;
  show('heal', 'again');
  $('write').disabled = !sure.holds;
  $('healed').textContent = sure.holds ? '' : 'The proof does not hold every time, so nothing is written into the running machine.';
}

async function write() {
  $('write').disabled = true;
  await alone(async () => {
    const start = performance.now();
    const same = await live.still(() => {
      if (!found.every(n => live.read(lists.at[n]) === lists.sick[n])) return false;
      live.write(found.map(n => [lists.at[n], lists.healthy[n]]));
      return true;
    });
    const took = performance.now() - start;
    if (!same) { $('healed').textContent = 'These words have changed since the machine was saved, so nothing was written.'; return; }
    const how = await live.health();
    state(how === 'healthy' ? 'healed' : 'still broken', how === 'healthy' ? 'healthy' : 'sick');
    $('healed').textContent = how === 'healthy' ? `Visitors get in again. The machine was held for ${took.toFixed(0)} ms and not restarted, and it still knows how many visitors it has let in.` : 'It is still broken.';
  });
}

async function reset() {
  await alone(async () => { await live.become(healthy.state, []); });
  $('field').textContent = $('progress').textContent = $('broke').textContent = $('healed').textContent = '';
  hide('find', 'heal', 'again');
  allow();
  state('healthy', 'healthy');
}

const safely = act => (...given) => act(...given).catch(wrong => { state('this page failed: ' + wrong.message, 'sick'); });
$('boot').onclick = safely(boot);
document.querySelectorAll('[data-fault]').forEach(one => { one.onclick = safely(() => broken(FAULTS[one.dataset.fault])); });
$('own').onsubmit = event => { event.preventDefault(); safely(broken)(['do ' + $('line').value]); };
$('search').onclick = safely(look);
$('write').onclick = safely(write);
$('reset').onclick = safely(reset);
