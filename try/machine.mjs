// One Linux machine in the emulator v86. It is told what to do over its serial line, and its memory can be read and written.
import {V86} from './v86/libv86.mjs';

export const MEMORY = 64 << 20;
const wait = ms => new Promise(done => setTimeout(done, ms));

export class Machine {
  // `files` gives wasm as a WebAssembly.Module, and bios, vga and, for a machine that starts from nothing, linux as ArrayBuffers.
  constructor(files, hear = () => {}, sent = () => {}) {
    this.sent = sent;
    this.said = '';
    this.broken = null;
    const options = {
      wasm_fn: async imports => (await WebAssembly.instantiate(files.wasm, imports)).exports,
      memory_size: MEMORY, vga_memory_size: 2 << 20, bios: {buffer: files.bios}, vga_bios: {buffer: files.vga},
      disable_speaker: true, autostart: !!files.linux,
    };
    if (files.linux) Object.assign(options, {bzimage: {buffer: files.linux}, cmdline: 'tsc=reliable mitigations=off random.trust_cpu=on console=ttyS0'});
    this.v86 = new V86(options);
    this.ready = new Promise(done => this.v86.add_listener('emulator-ready', done));
    this.v86.add_listener('serial0-output-byte', byte => { const letter = String.fromCharCode(byte); this.said += letter; hear(letter); });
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

  // Sends one line to the door, and gives its answer, or null.
  async ask(line, most = 5000) {
    this.said = '';
    this.sent(line);
    this.v86.serial0_send(line + '\n');
    const found = await this.until(/<([^<>]*)>\r?\n/, most);
    return found && found[1];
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

  async still(act) { await this.v86.stop(); try { return await act(); } finally { await this.v86.run(); } }
  save() { return this.still(async () => ({state: await this.v86.save_state(), memory: this.v86.read_memory(0, MEMORY).slice()})); }

  // A copy: the machine as it was saved, with some words changed before it goes on.
  async become(state, words) {
    await this.ready;
    await this.v86.stop();
    await this.v86.restore_state(state);
    this.broken = null;
    this.write(words);
    await this.v86.run();
  }
  read(at) { return new DataView(this.v86.read_memory(at, 4).slice().buffer).getUint32(0, true); }
  write(words) { for (const [at, value] of words) this.v86.write_memory(new Uint8Array(new Uint32Array([value]).buffer), at); }

  // Healthy when new clients are accepted and can close again. Void when the machine does not answer in a sensible way.
  async health(most = 5000) {
    for (let n = 0; n < 3; n++) {
      const came = await this.ask(`connect check${n}`, most);
      if (came === 'refused') return 'sick';
      if (!/^accepted \d+$/.test(came || '')) return 'void';
      if (await this.ask(`close check${n}`, most) !== 'closed') return 'void';
    }
    return 'healthy';
  }
}
