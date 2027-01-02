// Two diagrams of parts 2 and 3. They show the mechanism with made-up values, not a recorded run.
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches, STOP = Symbol('started again');
const two = value => value.toString(16).padStart(2, '0');
const say = (box, text) => { box.querySelector('.told').textContent = text; };

// Runs one animation at a time in a figure: a new one ends the one before.
function player() {
  let run;
  return async play => {
    const mine = run = {};
    const beat = ms => new Promise((done, fail) => setTimeout(() => mine === run ? done() : fail(STOP), calm ? 0 : ms));
    try { await play(beat); } catch (error) { if (error !== STOP) throw error; }
  };
}

function xor(box) {
  const PAGES = [0x4f, 0x91, 0x00, 0xc3, 0x7a, 0x1e, 0xe8, 0x55, 0x2b, 0xff, 0x08, 0x64, 0xd7, 0x3c, 0xa0, 0x19];
  const spare = PAGES.reduce((sum, one) => sum ^ one, 0), play = player();
  box.innerHTML = `<div class="pages">${PAGES.map((one, n) => `<button data-page="${n}" aria-label="Fail page ${n + 1}">${two(one)}</button>`).join('')}<b>${two(spare)}</b></div>
    <p class="sumline">XOR of what is left: <output>&ndash;</output></p><p class="told" role="status">Choose a page to fail it.</p>
    <div class="row"><button data-two>Fail two pages</button></div>
    <figcaption>Diagram with made-up values: 16 shared pages and their XOR page, one byte of each.</figcaption>`;
  const tiles = [...box.querySelectorAll('[data-page]')], out = box.querySelector('output'), last = box.querySelector('b');
  const clear = () => { [...tiles, last].forEach(one => { one.className = ''; }); tiles.forEach((one, n) => { one.textContent = two(PAGES[n]); }); out.textContent = '\u2013'; };
  const fail = one => { tiles[one].className = 'bad'; tiles[one].textContent = '??'; };
  const one = lost => play(async beat => {
    clear();
    fail(lost);
    say(box, `Page ${lost + 1} failed. It is taken away from every machine.`);
    await beat(900);
    let sum = 0;
    for (const [n, tile] of [...tiles, last].entries()) {
      if (n === lost) continue;
      sum ^= n < 16 ? PAGES[n] : spare;
      tile.className = 'used';
      out.textContent = two(sum);
      await beat(110);
    }
    say(box, 'The checksum fits, so the page is used.');
    await beat(900);
    [...tiles, last].forEach(tile => { tile.className = ''; });
    tiles[lost].className = 'good';
    tiles[lost].textContent = two(sum);
    say(box, `Page ${lost + 1} is back, in every machine that shares it.`);
  });
  box.onclick = event => {
    if (event.target.dataset.page) one(Number(event.target.dataset.page));
    if ('two' in event.target.dataset) play(async () => { clear(); fail(4); fail(10); say(box, 'Two lost pages in one group are refused. They are handed out to nobody, and a machine that asks for one ends.'); });
  };
}

function swap(box) {
  const play = player();
  box.innerHTML = `<div class="codes"><span>old code</span><span>new code</span>${'<i></i>'.repeat(5)}</div>
    <p class="sumline">pages from new code: <span class="ticks"></span></p><p class="told" role="status">Five machines run on the old code.</p>
    <div class="row"><button data-good>Swap in good code</button><button data-bad>Swap in faulty code</button></div>
    <figcaption>Diagram, not a recording. A box is a machine, and its row says which code answers its page faults.</figcaption>`;
  const machines = [...box.querySelectorAll('.codes i')], ticks = box.querySelector('.ticks');
  const tick = right => ticks.insertAdjacentHTML('beforeend', right ? '<i>ok</i>' : '<i class="bad">wrong</i>');
  const start = async beat => {
    machines.forEach(one => { one.className = ''; });
    ticks.textContent = '';
    say(box, 'New code is loaded. Its records have the same layout, so it may start.');
    await beat(1300);
    machines[0].className = 'new';
    say(box, 'One machine goes first. The others stay with the old code.');
    await beat(900);
  };
  const good = () => play(async beat => {
    await start(beat);
    for (let n = 0; n < 4; n++) { tick(true); await beat(350); }
    machines.forEach(one => { one.className = 'new'; });
    say(box, 'Then all machines. Pages are still checked.');
    for (let n = 0; n < 4; n++) { await beat(350); tick(true); }
    await beat(700);
    say(box, 'The new code is kept. No machine was paused.');
  });
  const bad = () => play(async beat => {
    await start(beat);
    for (let n = 0; n < 3; n++) { tick(true); await beat(350); }
    tick(false);
    machines[0].className = 'new hurt';
    say(box, 'A page is wrong. It is not mapped.');
    await beat(1300);
    machines[0].className = '';
    say(box, 'The old code is back, and the machine asks it again. It saw only a slow memory access.');
  });
  box.onclick = event => { if ('good' in event.target.dataset) good(); if ('bad' in event.target.dataset) bad(); };
}

xor(document.getElementById('xor'));
swap(document.getElementById('swap'));
