// One Linux machine in the emulator v86. It is told what to do over its serial line, and its memory can be read and written.
import {V86} from './v86/libv86.mjs';

export const MEMORY = 64 << 20;
const wait = ms => new Promise(done => setTimeout(done, ms));

export class Machine {
  // `files` gives wasm as a WebAssembly.Module, and bios, vga and, for a machine that starts from nothing, linux as ArrayBuffers.
  constructor(files, hear = () => {}, sent = () => {}) {
    this.sent = sent;
    this.said = '';
    this.asked = 0;
    this.broken = null;
    const options = {
      wasm_fn: async imports => (await WebAssembly.instantiate(files.wasm, imports)).exports,
      memory_size: MEMORY, vga_memory_size: 2 << 20, bios: {buffer: files.bios}, vga_bios: {buffer: files.vga},
      disable_speaker: true, autostart: !!files.linux,
    };
    if (files.linux) Object.assign(options, {bzimage: {buffer: files.linux}, cmdline: 'tsc=reliable mitigations=off random.trust_cpu=on console=ttyS0'});
    this.v86 = new V86(options);
    this.ready = new Promise(done => this.v86.add_listener('emulator-ready', done));
    this.v86.add_listener('serial0-output-byte', byte => { const letter = String.fromCharCode(byte); this.said += letter; if (this.said.length > 99999) this.said = this.said.slice(-999); hear(letter); });
  }

  async until(pattern, most) {
    const end = performance.now() + most;
    for (;;) {
      const found = this.said.match(pattern);
      if (found) return found;
      if (this.broken || performance.now() > end) return null;
      await wait(2);
    }
  }

  // Sends one line to the door, and gives its answer, or null. Only an answer with the number of this question counts.
  // The number 0 means that the question came in spoilt, by a rest of old input in a copy. Then it is asked again.
  async ask(line, most = 5000) {
    this.sent(line);
    for (let tries = 0; tries < 4; tries++) {
      this.said = '';
      this.v86.serial0_send(`${++this.asked} ${line}\n`);
      const found = await this.until(RegExp(`<${this.asked} ([^<>]*)>\\r?\\n|<0 what`), most);
      if (!found) return null;
      if (found[1] !== undefined) return found[1];
    }
    return null;
  }

  async run(command) {
    this.said = '';
    this.sent(command);
    this.v86.serial0_send(command + '; echo ready\n');
    if (!await this.until(/^ready\r?$/m, 20000)) throw Error('Linux does not answer');
  }

  async start(door) {
    if (!await this.until(/[#%$] $/, 120000)) throw Error('Linux did not start');
    this.v86.serial0_send('stty -echo; PS1=\n');
    await wait(200);
    await this.run('dmesg; uname -a');
    // Free memory still holds what starting Linux left there. Zeroes make each copy smaller, and faster to start.
    await this.run('dd if=/dev/zero of=/tmp/z bs=1M count=16; rm /tmp/z');
    this.v86.serial0_send('cat > /tmp/door.lua\n');
    await wait(300);
    for (const line of door.split('\n')) { this.v86.serial0_send(line + '\n'); await wait(4); }
    this.v86.serial0_send('\x04');
    await wait(200);
    this.sent('exec lua /tmp/door.lua');
    this.v86.serial0_send('exec lua /tmp/door.lua\n');
    for (let left = 20; left; left--) { await wait(200); if (await this.ask('do return', 1000) === 'done') return; }
    throw Error('the door did not start: ' + this.said.slice(-300));
  }

  // An emulator that has failed inside never says that it has stopped.
  async stop() {
    const late = {}, came = await Promise.race([this.v86.stop(), wait(10000).then(() => late)]);
    if (came === late) { this.broken = 'it does not stop'; throw Error('The emulator does not stop any more.'); }
  }
  async still(act) { await this.stop(); try { return await act(); } finally { await this.v86.run(); } }
  save() { return this.still(async () => ({state: await this.v86.save_state(), memory: this.v86.read_memory(0, MEMORY).slice()})); }

  // A copy: the machine as it was saved, with some words changed before it goes on.
  async become(state, words) {
    await this.ready;
    await this.stop();
    await this.v86.restore_state(state);
    this.broken = null;
    this.write(words);
    await this.v86.run();
  }
  read(at) { return new DataView(this.v86.read_memory(at, 4).slice().buffer).getUint32(0, true); }
  write(words) { for (const [at, value] of words) this.v86.write_memory(new Uint8Array(new Uint32Array([value]).buffer), at); }

  // Healthy when the server does all that it is there for: it lets in one client, then five at once, turns the sixth away,
  // and lets one in again after they have gone. Sick when it answers, but not so: `symptom` says what was wrong. Void when
  // it gives no valid answer, or none to a question in `most` milliseconds, or takes four times as long for all. The clients of this check have the same names as others.
  async health(most = 5000) {
    const inside = [], end = performance.now() + 4 * most, say = line => this.ask(line, Math.max(1, Math.min(most, end - performance.now())));
    const come = async () => {
      const name = `client${100 + Math.floor(Math.random() * 900)}x${inside.length}`, came = await say('connect ' + name);
      if (/^accepted \d+$/.test(came || '')) { inside.push(name); return true; }
      return came === 'refused' ? false : null;
    };
    const leave = async () => { while (inside.length) if (await say('close ' + inside.pop()) !== 'closed') return false; return true; };
    const sick = async symptom => { this.symptom = symptom; return await leave() ? 'sick' : 'void'; };
    for (const wanted of [1, 5, 1]) {
      for (let n = 0; n < wanted; n++) {
        const came = await come();
        if (came === null) return 'void';
        if (!came) return sick(wanted === 1 ? 'refused' : `${n} of 5`);
      }
      if (wanted === 5) { const sixth = await come(); if (sixth === null) return 'void'; if (sixth) return sick('no limit'); }
      if (!await leave()) return 'void';
    }
    this.symptom = '';
    return 'healthy';
  }

  // Is really every client turned away, or only some? Ten are asked.
  async refusesAll() {
    for (let n = 0; n < 10; n++) { const name = `client${1000 + n}`; if (await this.ask('connect ' + name) !== 'refused') { await this.ask('close ' + name); return false; } }
    return true;
  }
}
