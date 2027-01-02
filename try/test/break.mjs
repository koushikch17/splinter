// Breaks the page's Linux on purpose, fault after fault, and lets the page's own search, proof and heal work on each.
// node break.mjs TRY-FOLDER FAULTS.json SHARD SHARDS OUT.jsonl [SECONDS]
import fs from 'fs';
import {pathToFileURL} from 'url';
const [T, list, shard, shards, out, seconds = '1000000'] = process.argv.slice(2);
const {Machine, MEMORY} = await import(pathToFileURL(T + '/machine.mjs'));
const {differing, search, proof} = await import(pathToFileURL(T + '/search.mjs'));
const bytes = name => { const x = fs.readFileSync(T + '/' + name); return x.buffer.slice(x.byteOffset, x.byteOffset + x.length); };
const files = {wasm: await WebAssembly.compile(bytes('v86/v86.wasm')), bios: bytes('v86/seabios.bin'), vga: bytes('v86/vgabios.bin')};
const wait = ms => new Promise(done => setTimeout(done, ms));
let crashed = null;
for (const kind of ['uncaughtException', 'unhandledRejection']) process.on(kind, wrong => { crashed = String(wrong && wrong.message || wrong).slice(0, 160); for (const m of [live, copy]) if (m) m.broken = crashed; });
let live, copy;
const fresh = async () => { const m = new Machine(files); await m.ready; return m; };
const within = (act, ms) => Promise.race([act, wait(ms).then(() => { throw Error('took longer than ' + ms); })]);

live = new Machine({...files, linux: bytes('linux/linux.bin')});
await live.start(fs.readFileSync(T + '/door.lua', 'utf8'));
for (let n = 0; n < 2; n++) await live.health();
const clean = await live.save();
copy = await fresh();

// Stricter than the page: five get in, the sixth does not, and when they have gone one gets in again.
async function strict(m, most = 3000) {
  for (let n = 0; n < 5; n++) if (!/^accepted/.test(await m.ask('connect s' + n, most) || '')) return `client ${n + 1} of 5 not accepted`;
  if (await m.ask('connect s5', most) !== 'refused') return 'NO LIMIT: the 6th client is accepted';
  for (let n = 0; n < 5; n++) if (await m.ask('close s' + n, most) !== 'closed') return 'a client cannot close';
  return /^accepted/.test(await m.ask('connect s6', most) || '') && await m.ask('close s6', most) === 'closed' ? 'ok' : 'not accepted after all had gone';
}

const random = seed => () => (seed = Math.imul(seed ^ seed >>> 15, 0x2c1b3c6d) + 0x9e3779b9 | 0, ((seed ^ seed >>> 13) >>> 0) / 2 ** 32);

async function one(fault) {
  const result = {name: fault.name, group: fault.group, said: []};
  crashed = null;
  if (live.broken) { try { live.v86.destroy(); } catch {} live = await fresh(); }
  await within(live.become(clean.state, []), 20000);
  const reset = await live.health(10000);
  if (reset !== 'healthy') { result.end = 'HARNESS: clean state not healthy'; result.reset = [reset, live.symptom, live.said.slice(-200)]; live.broken = 'x'; return result; }
  for (let n = 0; n < 3; n++) { await live.ask('connect c' + n); await live.ask('close c' + n); } // the page's clients
  const before = await live.save();
  if (fault.flips) { // random bits of memory in use, outside addresses, as a broken chip or a wild write would
    const next = random(fault.seed), words = new Uint32Array(before.memory.buffer), used = [];
    while (used.length < fault.flips) { const n = Math.floor(next() * words.length); if (words[n] !== 0 && (!fault.from || (n * 4 >= fault.from && n * 4 < fault.to))) used.push([n * 4, (words[n] ^ (1 << Math.floor(next() * 32))) >>> 0]); }
    await live.still(() => live.write(used));
    result.said.push(used.map(([at, v]) => at.toString(16) + ':' + v.toString(16)).join(' '));
  }
  for (const line of fault.lines || []) { const answer = await live.ask(line.replace(/[^ -~]/g, ' '), 15000); result.said.push(answer); if (answer === null) break; }
  result.how = live.broken || result.said.at(-1) === null ? 'void' : await live.health();
  result.symptom = live.symptom;
  if (live.broken) result.crash = live.broken;
  if (result.how === 'healthy') { result.strict = await strict(live); result.end = result.strict === 'ok' ? 'no harm' : 'harm the page does not see'; return result; }
  if (result.how === 'void') { result.end = 'no valid answer'; return result; }
  const sick = await live.save(), lists = differing(before.memory, sick.memory), states = {healthy: before.state, sick: sick.state};
  result.words = lists.at.length;
  let patience = 5000, copies = 0, voids = 0;
  const trial = async (words, base) => {
    copies++;
    if (copy.broken) { try { copy.v86.destroy(); } catch {} copy = await fresh(); crashed = null; }
    const values = base === 'sick' ? lists.healthy : lists.sick;
    try {
      await within(copy.become(states[base], words.map(n => [lists.at[n], values[n]])), 15000);
      const start = performance.now(), came = await copy.health(patience);
      trial.why = [came, copy.symptom, copy.said.slice(-120)];
      trial.took = performance.now() - start;
      await copy.v86.stop();
      if (came === 'void') voids++;
      return copy.broken ? 'void' : came;
    } catch (wrong) { copy.broken = wrong.message; voids++; return 'void'; }
  };
  let slowest = 0;
  for (const warm of [false, true]) for (const base of ['healthy', 'sick', 'healthy', 'sick']) {
    const came = await trial([], base);
    if (came !== base) { result.end = 'controls failed'; result.control = [base, ...trial.why, warm]; return result; }
    if (warm) slowest = Math.max(slowest, trial.took);
  }
  patience = Math.min(3000, Math.max(1000, 8 * slowest));
  copies = 0;
  const start = performance.now(), searching = async (words, base) => { const came = await trial(words, base); return came === 'sick' && copy.symptom !== result.symptom ? 'other' : came; }, found = await search(lists.at, searching, 1, () => performance.now() - start > 60000);
  Object.assign(result, {copies, voids, seconds: +((performance.now() - start) / 1000).toFixed(1), patience: Math.round(patience)});
  if (!found) { result.end = 'not found'; return result; }
  result.found = found.map(n => [lists.at[n], lists.healthy[n], lists.sick[n]].map(v => v.toString(16)));
  patience = 5000;
  const sure = await proof(found, trial, 1);
  result.proof = [sure.cures, sure.breaks];
  if (!sure.holds) { result.end = 'refused by the proof'; return result; }
  for (let n = 0; n < 4; n++) if (await live.ask('connect walker' + n) !== 'refused') await live.ask('close walker' + n); // clients go on
  const same = await live.still(() => { if (!found.every(n => live.read(lists.at[n]) === lists.sick[n])) return false; live.write(found.map(n => [lists.at[n], lists.healthy[n]])); return true; });
  if (!same) { result.end = 'word changed, nothing written'; return result; }
  result.after = await live.health(); result.afterSymptom = live.symptom;
  if (result.after !== 'healthy') { result.end = 'WRITTEN BUT STILL SICK'; return result; }
  result.strict = await strict(live);
  result.end = result.strict === 'ok' ? 'healed' : 'healed, but not whole';
  return result;
}

const faults = JSON.parse(fs.readFileSync(list, 'utf8')).filter((_, n) => n % +shards === +shard);
const done = new Set(fs.existsSync(out) ? fs.readFileSync(out, 'utf8').trim().split('\n').filter(Boolean).map(line => JSON.parse(line).name) : []);
const end = Date.now() + +seconds * 1000;
for (const fault of faults) {
  if (done.has(fault.name)) continue;
  if (Date.now() > end) break;
  const start = Date.now();
  let result;
  try { result = await within(one(fault), 300000); } catch (wrong) { result = {name: fault.name, group: fault.group, end: 'HARNESS: ' + wrong.message}; live.broken = copy.broken = 'late'; }
  result.total = +((Date.now() - start) / 1000).toFixed(1);
  fs.appendFileSync(out, JSON.stringify(result) + '\n');
  console.log(result.total, result.name, '->', result.end, result.found ? JSON.stringify(result.found) : '', result.strict || '');
}
process.exit(0);
