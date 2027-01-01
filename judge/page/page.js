// The page shows recorded runs. Every answer is looked up in DATA, and what is not there is said to be not tried.
'use strict';
const $ = id => document.getElementById(id);
const count = n => n.toLocaleString('en-US');
const SIGN = {h: '✓', s: '✗', v: '·'};
const TILE = 8;

function make(tag, attributes = {}, ...inside) {
  const one = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (name.startsWith('on')) one.addEventListener(name.slice(2), value);
    else if (value !== false && value != null) one.setAttribute(name, value === true ? '' : value);
  }
  one.append(...inside);
  return one;
}

// What is different between the two bugs, in words. Every number comes from the record.
const TELL = {
  envoy: {
    button: 'Envoy lets nobody in',
    lead: c => `Envoy is a program that stands in front of others and lets people in. Ours stopped: it let nobody in any more, though every program still ran. We had saved the machine while it was well, and again when it was sick. Between the two, ${count(c.words)} words of its memory had changed (a word is 8 bytes). One of them keeps it sick.`,
    bug: 'It is a real bug, <a href="https://github.com/envoyproxy/envoy/issues/50320">Envoy issue 50320</a>.',
    sick: 'still lets nobody in', well: 'lets people in again', well_base: 'still lets people in', sick_base: 'now lets nobody in',
    meaning: c => `It is the number of open connections. In the sick machine it fell below zero. Read as a number without a sign, that is the largest there is, far over the limit of 50, so nobody may come in. The healthy value is ${parseInt(c.healthy, 16)}, and one client is connected.`,
    second: 'The search was given one question: do three new connections get an answer? The checker asks another one: does the limit still hold? Exactly 50 connections may be in, the next must be refused, and a place that becomes free can be used again. Five values made up at that moment must go in and come out.',
    fooled: c => `The last row is why this matters. A count of 0 instead of ${parseInt(c.healthy, 16)} is a wrong cure. The first question is content with it. The second one sees that ${/in (\d+) of/.exec(c.again.copies.at(-1).said)[1]} connections get in where 50 may.`,
  },
  speaker: {
    button: 'virtax ignores a switch',
    lead: c => `virtax runs virtual machines, and one of its programs learns from a network switch where to send things. The switch went silent and came back, and since then the program took no new route from it, though every program still ran. Between the healthy and the sick machine, ${count(c.words)} words of memory had changed (a word is 8 bytes). One of them keeps it sick.`,
    bug: 'It is a real bug in virtax itself, <a href="https://github.com/boxd-sh/virtax/issues/3139">virtax issue 3139</a>.',
    sick: 'still takes no new route', well: 'takes new routes again', well_base: 'still takes new routes', sick_base: 'now takes no new route',
    meaning: () => 'One byte of it differs, 00 and 01. From reading the code it fits the mark that says whether the check of the switch succeeded. We did not confirm that with the program\'s own symbols.',
    second: 'The search was given one question: is one new route taken? The checker tells three routes made up at that moment, takes one back, which must go here too, and then pulls the cable: none may stay.',
    fooled: () => '',
  },
};

let name = 'envoy', bug, view, chosen, base, size, tried, marks, found;

function choose(next) {
  name = next;
  bug = DATA.cases[name];
  view = {level: 'blocks'};
  base = 's'; size = 1; tried = 0; found = false;
  chosen = new Set();
  marks = {};
  $('word').hidden = true;
  $('reveal').hidden = false;
  no_answer();
  top_part(); draw(); fool_form(); raw();
}

function no_answer() {
  $('answer').className = 'answer';
  $('answer').replaceChildren(make('p', {}, 'Choose a part of the memory above, then start a copy of the machine with it.'));
}

// ---- the top ----

function top_part() {
  const tell = TELL[name];
  buttons($('cases'), Object.keys(TELL).filter(one => DATA.cases[one]).map(one => [one, TELL[one].button]), name, choose);
  $('title').textContent = `One of these ${count(bug.words)} words is wrong. Which one?`;
  $('lead').innerHTML = `${tell.lead(bug)} ${tell.bug}`;
  $('recorded').textContent = `This is a recording. Nothing runs now, and nothing is made up: each answer below came from a real copy of the machine, started on a GitHub server on ${bug.run.day}. What was never tried is called "not tried".`;
  $('strip-text').textContent = `The whole memory of the machine, 512 MiB from left to right. Each line is a page of 4 KiB that differs, ${count(bug.pages)} in all. The black mark is what you have chosen.`;
  strip();
}

function strip() {
  const canvas = $('strip'), wide = canvas.clientWidth, more = window.devicePixelRatio || 1, colour = getComputedStyle(document.documentElement);
  canvas.width = wide * more; canvas.height = 44 * more;
  const draw = canvas.getContext('2d');
  draw.scale(more, more);
  const at = n => bug.order[n][0] / bug.memory_pages * wide;
  draw.globalAlpha = .55;
  draw.fillStyle = colour.getPropertyValue('--void');
  bug.order.forEach((_, n) => draw.fillRect(at(n), 10, 1, 24));
  draw.globalAlpha = 1;
  draw.fillStyle = colour.getPropertyValue('--ink');
  for (const n of pages_chosen()) draw.fillRect(at(n) - .5, 0, 2, 44);
  canvas.setAttribute('aria-label', `${bug.pages} pages that differ, spread over 512 MiB of memory`);
}

function pages_chosen() {
  if (view.level === 'blocks') return [...chosen].flatMap(block => range(block * TILE, Math.min(bug.order.length, (block + 1) * TILE)));
  return view.level === 'pages' ? [...chosen] : [view.page];
}

const range = (from, to) => Array.from({length: Math.max(0, to - from)}, (_, n) => from + n);

function buttons(where, list, now, act) {
  where.replaceChildren(...list.map(([value, text]) => make('button', {type: 'button', 'aria-pressed': String(value === now), onclick: () => act(value)}, text)));
}

const record = (to, text) => make('p', {class: 'small-text'}, 'Raw record: ', make('a', {href: to}, text || to.split('/').pop()));

// ---- the search ----

const blocks = () => Math.ceil(bug.order.length / TILE);

// The name under which the answer for what is chosen was recorded, or null when such a copy was never asked for.
function key() {
  const some = [...chosen].sort((a, b) => a - b);
  if (!some.length) return null;
  if (view.level === 'words') return some.length === 1 ? `${base}w0.${bug.home_words[some[0]][0]}` : null;
  if (view.level === 'pages') {
    if (some.length === 1) return `${base}p1.${some[0]}`;
    const whole = range(view.block * TILE, Math.min(bug.order.length, (view.block + 1) * TILE));
    return some.length === whole.length ? `${base}b${TILE}.${view.block}` : null;
  }
  for (let many = 1; many < 2 * blocks(); many *= 2) {
    const first = Math.floor(some[0] / many);
    const whole = range(first * many, Math.min(blocks(), (first + 1) * many));
    if (whole.length === some.length && whole.every((one, n) => one === some[n])) {
      // At the end of the memory a large block may hold no more than a small one: the same words, so the same question.
      const known = [many, many * 2, many * 4, many * 8].map(big => [big, `${base}b${TILE * big}.${Math.floor(some[0] / big)}`])
        .find(([big, text]) => bug.answers[text] && Math.min(blocks(), (Math.floor(some[0] / big) + 1) * big) - Math.floor(some[0] / big) * big === some.length);
      return known ? known[1] : `${base}b${TILE * many}.${first}`;
    }
  }
  return null;
}

function how_many_words() {
  if (view.level === 'words') return chosen.size;
  return pages_chosen().reduce((sum, n) => sum + bug.order[n][1], 0);
}

const mark_of = (level, n) => marks[`${base} ${level} ${n}`];

function cells() {
  const open = mark => mark ? ` ${{h: 'cured', s: 'no change', v: 'said nothing'}[mark]}` : '';
  if (view.level === 'blocks') {
    const show = $('show').checked && base === 's' ? Object.fromEntries(bug.search.filter(one => one[0] >= 0).reverse().map(one => [one[0], one[1]])) : {};
    return range(0, blocks()).map(n => ({n, mark: mark_of('b', n) || show[n], tried: show[n], face: String(n + 1), label: `block ${n + 1}`}));
  }
  if (view.level === 'pages') {
    return range(view.block * TILE, Math.min(bug.order.length, (view.block + 1) * TILE)).map(n => ({
      n, mark: mark_of('p', n), face: `page ${n % TILE + 1}`, more: `${bug.order[n][1]} words`, label: `page ${n % TILE + 1}, ${bug.order[n][1]} words`}));
  }
  return bug.home_words.map(([at], n) => ({n, mark: mark_of('w', n), face: at.toString(16), label: `the word at ${at.toString(16)}`})).map(one => ({...one, label: one.label + open(one.mark)}));
}

function draw() {
  const tell = TELL[name], down = base === 's';
  $('how').textContent = `The ${count(bug.order.length)} pages that differ and hold more than addresses are cut into ${blocks()} blocks. Choose one or more, and start a copy of the ${down ? 'sick' : 'healthy'} machine in which these words have the ${down ? 'healthy' : 'sick'} values. ${down ? 'A copy that gets well had the wrong word among them.' : 'A copy that falls sick most likely got the wrong word.'} Words that look like an address are left out, because most machines die of them.`;
  buttons($('ways'), [['s', 'Healthy values into the sick machine'], ['h', 'Sick values into the healthy machine']], base, next => { base = next; chosen.clear(); no_answer(); draw(); });
  const many = [];
  for (let n = 1; n < blocks(); n *= 2) many.push([n, n === 1 ? '1 block at a time' : String(n)]);
  many.push([blocks(), 'all']);
  $('sizes').hidden = view.level !== 'blocks';
  buttons($('sizes'), many, size, next => { size = next; draw(); });
  $('crumbs').replaceChildren(
    ...(view.level === 'blocks' ? ['All blocks'] : [make('button', {type: 'button', onclick: () => go({level: 'blocks'})}, '← All blocks')]),
    ...(view.level === 'pages' ? [`Block ${view.block + 1}: its pages`] : []),
    ...(view.level === 'words' ? [make('button', {type: 'button', onclick: () => go({level: 'pages', block: Math.floor(view.page / TILE)})}, `Block ${Math.floor(view.page / TILE) + 1}`), `Page ${view.page % TILE + 1}: each box is one word, named by its address`] : []));

  const field = $('field'), before = field.contains(document.activeElement) ? Number(document.activeElement.dataset.n) : null, scrolled = field.scrollTop;
  field.className = `field ${{blocks: '', pages: 'big', words: 'words'}[view.level]}`;
  const list = cells();
  const stop = list.some(one => one.n === before) ? before : chosen.size ? Math.min(...chosen) : list[0].n;
  field.replaceChildren(...list.map(one => make('button', {
    type: 'button', class: `cell ${one.mark || ''} ${chosen.has(one.n) ? 'chosen' : ''} ${one.tried ? 'tried' : ''}`, 'data-n': one.n, tabindex: one.n === stop ? 0 : -1,
    'aria-pressed': String(chosen.has(one.n)), 'aria-label': `${one.label}${one.mark ? ', ' + {h: 'healthy', s: 'sick', v: 'said nothing'}[one.mark] : ''}`, onclick: () => pick(one.n)},
    one.mark && view.level === 'blocks' ? SIGN[one.mark] : one.face, ...(one.more ? [make('small', {}, one.more)] : []), ...(one.mark && view.level === 'pages' ? [SIGN[one.mark]] : []))));
  field.scrollTop = scrolled;
  if (before !== null) field.querySelector(`[data-n="${stop}"]`).focus({preventScroll: true});

  $('legend').replaceChildren(...[['chosen', '', 'chosen'], ['s', SIGN.s, 'that copy was sick'], ['h', SIGN.h, 'that copy was healthy'], ['v', SIGN.v, 'that copy said nothing: it crashed or hung']]
    .map(([kind, sign, text]) => make('li', {}, make('span', {class: `key ${kind}`, 'aria-hidden': 'true'}, sign), text)));
  const words = how_many_words();
  $('start').textContent = chosen.size ? `Start a copy with ${count(words)} ${words === 1 ? 'word' : 'words'}` : 'Start a copy';
  $('start').disabled = !chosen.size;
  $('clear').disabled = !chosen.size;
  const first = bug.search.findIndex(one => one[1] === 'h');
  $('tally').textContent = `You have started ${count(tried)} ${tried === 1 ? 'copy' : 'copies'}. Splinter did not know either: it started ${bug.search.length} until it had the word, and ${first + 1} until the first one got well. It starts four at a time.`;
  strip();
}

function go(next) {
  view = next;
  chosen.clear();
  no_answer();
  draw();
}

function pick(n) {
  const now = view.level === 'blocks' ? range(Math.floor(n / size) * size, Math.min(blocks(), (Math.floor(n / size) + 1) * size)) : [n];
  const all = now.every(one => chosen.has(one));
  if (!$('add').checked) chosen.clear();
  now.forEach(one => all && $('add').checked ? chosen.delete(one) : chosen.add(one));
  draw();
}

$('field').addEventListener('keydown', event => {
  const list = [...$('field').children], at = list.indexOf(document.activeElement);
  if (at < 0) return;
  const top = list[0].offsetTop, across = Math.max(1, list.filter(one => one.offsetTop === top).length);
  const to = {ArrowRight: at + 1, ArrowLeft: at - 1, ArrowDown: at + across, ArrowUp: at - across, Home: 0, End: list.length - 1}[event.key];
  if (to === undefined) return;
  event.preventDefault();
  if (!list[to]) return;
  list[at].tabIndex = -1;
  list[to].tabIndex = 0;
  list[to].focus();
});

function start() {
  const tell = TELL[name], asked = key(), known = asked && bug.answers[asked], box = $('answer');
  const words = how_many_words(), what = `${count(words)} ${words === 1 ? 'word' : 'words'}`;
  if (!known) {
    box.className = 'answer';
    box.replaceChildren(make('p', {}, make('b', {}, 'Not tried.')), make('p', {}, `No copy was ever started with exactly these ${what}, so nobody knows. ${view.level === 'blocks' ? 'Recorded are: one block, and 2, 4, 8 and more that lie together, as the buttons above choose them' + (base === 'h' ? '; for the healthy machine, only one block at a time' : '') + '.' : view.level === 'pages' ? 'Recorded are single pages' + (base === 'h' ? ' of the block that holds the wrong word' : '') + ', and whole blocks.' : 'Recorded is each word alone.'}`));
    return;
  }
  tried += 1;
  const [outcome, time] = known, turned = outcome !== 'v' && outcome !== base;
  for (const n of chosen) {
    const level = view.level[0];
    if (chosen.size === 1 || !mark_of(level, n)) marks[`${base} ${level} ${n}`] = outcome;
  }
  const end = outcome === 'v' ? 'said nothing' : base === 's' ? (turned ? tell.well : tell.sick) : (turned ? tell.sick_base : tell.well_base);
  const lines = [make('p', {}, make('b', {}, outcome === 'v' ? 'This copy said nothing.' : `This copy ${end}.`)),
    make('p', {}, `A copy of the ${base === 's' ? 'sick' : 'healthy'} machine got the ${base === 's' ? 'healthy' : 'sick'} values of ${what}. It was started, asked and removed in ${(time / 1000).toFixed(1)} s. `,
      outcome === 'v' ? 'It crashed or never answered: some value did not fit to the rest of its memory. That tells nothing about the wrong word. Try fewer at once: look inside, page by page.'
        : turned && base === 'h' ? (words === 1 ? '' : 'So the wrong word is among them, or other sick values here harm it too. The other direction tells.') : turned ? (words === 1 ? '' : 'So the wrong word is among them.') : words === 1 ? 'So it is not this one.' : 'So the wrong word is not among them, or another of these words hides it.')];
  if (view.level === 'blocks' && chosen.size === 1) lines.push(make('p', {}, make('button', {type: 'button', onclick: () => go({level: 'pages', block: [...chosen][0]})}, 'Look inside this block')));
  if (view.level === 'pages' && chosen.size === 1) {
    lines.push([...chosen][0] === bug.home ? make('p', {}, make('button', {type: 'button', onclick: () => go({level: 'words', page: bug.home})}, 'Look at the words of this page'))
      : make('p', {class: 'small-text'}, 'The words of this page were not tried one by one.'));
  }
  if (view.level === 'words' && turned) {
    found = true;
    lines.push(make('p', {}, `This is the word. You needed ${count(tried)} ${tried === 1 ? 'copy' : 'copies'}.`));
    reveal();
  }
  box.className = `answer ${outcome}`;
  box.replaceChildren(...lines);
  draw();
}

// ---- the word and its proof ----

function dots(list) {
  return make('span', {class: 'dots', role: 'img', 'aria-label': list.map(one => ({h: 'healthy', s: 'sick', v: 'nothing'}[one])).join(', ')}, ...list.map(one => make('span', {class: `key ${one}`, 'aria-hidden': 'true'}, SIGN[one])));
}

function differing(value, other) {
  const line = make('span', {class: 'mono'});
  for (let n = 0; n < 16; n += 2) line.append(value.slice(n, n + 2) === other.slice(n, n + 2) ? value.slice(n, n + 2) : make('em', {}, value.slice(n, n + 2)));
  return line;
}

const of = (list, wanted) => `${list.filter(one => one === wanted).length} of ${list.length}`;

function reveal() {
  const tell = TELL[name], {cure, reverse, random} = bug.proof, heal = bug.heal;
  const row = (text, list) => make('div', {}, make('span', {}, text), dots(list));
  const rows = [...new Set(bug.again.copies.map(one => one.what))].map(what => {
    const list = bug.again.copies.filter(one => one.what === what);
    const say = test => list.every(one => one[test]) ? 'content' : list.some(one => one[test]) ? 'not always' : 'not content';
    return make('tr', {}, make('td', {}, `${what}, ${list.length} copies`), make('td', {}, say('first_check')), make('td', {}, say('second_check')), make('td', {class: 'mono'}, list[0].said));
  });
  const kept = Object.entries(heal.kept).map(([what, two]) => make('li', {}, `${what}: ${two.after}`));
  $('word').replaceChildren(
    make('p', {}, 'The word at ', make('span', {class: 'mono'}, '0x' + bug.at.toString(16)), ' of the machine\'s memory. Splinter found out whose it is: ', make('span', {class: 'mono'}, bug.name), '.'),
    make('div', {class: 'values'},
      make('div', {class: 'value s'}, 'In the sick machine', differing(bug.sick, bug.healthy)),
      make('div', {class: 'value h'}, 'In the healthy machine', differing(bug.healthy, bug.sick))),
    make('p', {}, tell.meaning(bug)),
    make('h3', {}, 'Both directions'),
    make('p', {}, 'That it cures is half of a proof. The same word must also break a machine that is well, and other words must not help.'),
    make('div', {class: 'rows'},
      row(`The healthy value in a sick copy: healthy in ${of(cure, 'h')}`, cure),
      row(`The sick value in a healthy copy: sick in ${of(reverse, 's')}`, reverse),
      row(`Another word in a sick copy: healthy in ${of(random, 'h')}`, random)),
    record(`../records/${name}/copies.jsonl.xz`),
    make('h3', {}, 'The machine itself, healed while it ran'),
    make('p', {}, `It was ${heal.before.health}, was held still for ${(heal.answer.held_us / 1000).toFixed(1)} ms while the word was compared and written, and was ${heal.after.health} after it. ${heal.before.programs === heal.after.programs ? 'No program was started again.' : 'A program was started again.'}`),
    make('ul', {class: 'facts'}, ...kept),
    record(`../records/${name}/heal.json`),
    make('h3', {}, 'A second question, asked by the checker'),
    make('p', {}, `${tell.second} It is asked with virtax's own command, without Splinter.`),
    make('div', {class: 'scroll'}, make('table', {}, make('thead', {}, make('tr', {}, ...['Copies', 'First question', 'Second question', 'What the first of them said'].map(one => make('th', {}, one)))), make('tbody', {}, ...rows))),
    make('p', {}, tell.fooled(bug)),
    record(`../records/${name}/again.json`));
  $('word').hidden = false;
  $('reveal').hidden = true;
}

// ---- the heal, cut off ----

const KINDS = {order: 'The order itself: compare and write', chain: 'The whole way: practise on a copy first'};
const VICTIMS = {
  order: {vx: 'vx, the command', control: 'control node', worker: 'worker', monitor: 'monitor, which runs the machine'},
  chain: {safe_heal: 'safe_heal, which practises first', splinter: 'splinter itself', 'vx-before': 'vx, before it asks', 'vx-after': 'vx, before it tells', control: 'control node', worker: 'worker', monitor: 'monitor of the machine'},
};
let kind = 'order', victim = 'worker';

function cut_part() {
  const there = Object.entries(VICTIMS[kind]).filter(([one]) => DATA.cuts[kind][one]);
  if (!there.some(([one]) => one === victim)) victim = there[0][0];
  buttons($('kinds'), Object.entries(KINDS), kind, next => { kind = next; $('step').value = 0; cut_part(); });
  buttons($('victims'), there, victim, next => { victim = next; cut_part(); });
  const list = DATA.cuts[kind][victim];
  $('step').max = list.length - 1;
  $('step').oninput = () => cut_one(list);
  if (Number($('step').value) === 0) $('step').value = Math.max(0, list.findIndex(one => one.step.startsWith('33 of 64 written')));
  cut_one(list);
  const ends = {};
  let all = 0;
  for (const part of ['order', 'chain']) for (const [who, some] of Object.entries(DATA.cuts[part])) for (const one of some) {
    if (!one.reached) continue;
    all += 1;
    const end = who === 'monitor' ? 'monitor' : one.after.memory.startsWith('mixed') ? 'mixed' : one.after.memory;
    ends[end] = (ends[end] || 0) + 1;
  }
  $('cut-file').replaceChildren(record(`../cut/results/${kind}-${victim}.json`));
  $('cut-sum').textContent = `In all ${count(all)} cuts: all old ${ends.old || 0} times, all new ${ends.new || 0} times, mixed ${ends.mixed || 0} times. In ${ends.monitor || 0} of them we killed the monitor. It is the program that runs the machine, so the machine ends with it: that is how virtax works, and not something a heal can save.`;
}

function cell_box(old, fresh, label) {
  const box = make('div', {class: 'cells', role: 'img', 'aria-label': label});
  for (let n = 0; n < 64; n++) box.append(make('i', {class: n < fresh ? 'n' : n < fresh + old ? 'o' : ''}));
  return box;
}

function amounts(memory) {
  if (memory === 'old') return [64, 0];
  if (memory === 'new') return [0, 64];
  const seen = /(\d+) old, (\d+) new/.exec(memory || '');
  return seen ? [Number(seen[1]), Number(seen[2])] : [0, 0];
}

const HELD = {vx: 'vx', control: 'the control node', worker: 'the worker', monitor: 'the monitor'};

function cut_one(list) {
  const n = Number($('step').value), one = list[n];
  $('step-name').textContent = `Step ${n + 1} of ${list.length}: ${kind === 'chain' ? (victim === 'vx-after' ? 'just after ' : 'just before ') + chain_words(one.step) : one.step}`;
  $('step').setAttribute('aria-valuetext', $('step-name').textContent);
  if (!one.reached) {
    $('cut').replaceChildren(make('div', {class: 'panel'}, make('p', {}, 'Not tried: this step could not be reached. ' + (one.why || ''))));
    return;
  }
  const after = one.after, [old, fresh] = amounts(after.memory), lines = [];
  const left = make('div', {class: 'panel'}, make('h3', {}, 'At the moment of the kill'));
  if (kind === 'order') {
    left.append(cell_box(one.old, one.new, `${one.old} old words, ${one.new} new words`), make('p', {}, `${one.old} words old, ${one.new} new. ${HELD[one.held][0].toUpperCase() + HELD[one.held].slice(1)} was stopped exactly here, and then ${victim === one.held ? 'it' : HELD[victim]} was killed.`),
      make('p', {class: 'small-text'}, one.old && one.new ? 'The machine is held still at this moment, so no program in it can see the mix.' : ''));
  } else left.append(make('p', {}, `The call is: `, make('span', {class: 'mono'}, `vx ${one.step}`)), make('p', {class: 'small-text'}, 'safe_heal does all its work by calling vx. Each call is one step. ' + (victim === 'vx-after' ? 'vx did what it was asked, and was killed before it could say so.' : 'The program was killed just before it.')));
  const right = make('div', {class: 'panel'}, make('h3', {}, 'The running machine after it'));
  if (after.memory === 'gone') {
    right.append(make('p', {}, 'The machine has ended with its monitor. Its memory is gone, and the heal cannot be asked again.'), make('p', {}, `virtax says about it: ${(one.end || after).phase}.`));
  } else {
    right.append(cell_box(old, fresh, after.memory), make('p', {}, {old: 'All 64 words are old.', new: 'All 64 words are new.'}[after.memory] || after.memory));
    lines.push(`It is ${after.phase}, and ${after.health}.`, `The connection that was open all along: ${after.old_connection === '+PONG' ? 'answers' : after.old_connection}.`,
      `Values stored after the healthy point: ${after.later_values} of 20 are there.`, `Programs started again: ${after.same_programs && after.same_start ? 'none' : 'yes'}.`, `A program in the machine that reads the words all the time saw a mix ${after.mixed} times.`);
    if (one.end) lines.push(one.never ? 'Asked again, the heal did not finish.' : `Asked again, the heal was done: ${one.end.memory}, ${one.end.health}.`);
    const rest = Object.entries(one.left || {}).filter(([what]) => what !== 'undo file');
    lines.push(rest.length ? `Left behind: ${rest.map(([what, many]) => `${many} ${what}`).join(', ')}.` : 'Nothing is left behind.');
    right.append(make('ul', {class: 'facts'}, ...lines.map(text => make('li', {}, text))));
  }
  $('cut').replaceChildren(left, right);
}

function chain_words(step) {
  for (const [begin, text] of [['machine heal mch 64 words --undo', 'the running machine is healed'], ['machine heal', 'the practice copy is healed'], ['machine capture', 'the machine is captured'], ['point wait', 'the capture is waited for'],
    ['disk copy', 'the copy gets its disk'], ['machine create', 'the copy is started'], ['machine wait', 'the copy is waited for'], ['machine stop', 'the copy is stopped'], ['machine remove', 'the copy is removed'], ['point remove', 'the capture is removed'],
    ['machine list', 'it looks for copies that are left'], ['disk list', 'it looks for disks that are left'], ['point list', 'it looks for captures that are left'], ['machine exec', 'a health check'], ['machine get', 'a look at a machine'], ['machine fs read', 'a look into a machine']]) if (step.startsWith(begin)) return text;
  return `"vx ${step}"`;
}

function broken_part() {
  const row = one => make('tr', {}, make('td', {}, one.heal), make('td', {}, one.the_machine_changed_a_word_first ? 'the machine had just changed a word itself' : one.cut_after_words === 64 ? 'not cut off' : `cut off after ${one.cut_after_words} word${one.cut_after_words === 1 ? '' : 's'}`),
    make('td', {}, one.the_machine_changed_a_word_first ? (one.its_value_is_kept ? 'the machine\'s own value is kept' : 'the machine\'s own value is lost') : one.memory), make('td', {}, one.mixed_looks_of_the_watcher === undefined ? '' : `${one.mixed_looks_of_the_watcher} of ${one.looks} looks`));
  $('broken').replaceChildren(make('thead', {}, make('tr', {}, ...['Heal', 'What happened', 'The 64 words after it', 'A program inside saw a mix in'].map(one => make('th', {}, one)))), make('tbody', {}, ...DATA.cuts.broken.map(row)));
}

// ---- the checker ----

function fool_form() {
  const field = (id, text, value, more = {}) => make('label', {}, text, make('input', {id, value, autocomplete: 'off', spellcheck: 'false', ...more}));
  const list = (id, text, values, now) => make('label', {}, text, make('select', {id}, ...values.map(([value, name]) => make('option', {value, selected: value === now}, name))));
  $('fool').replaceChildren(
    field('f-sick', 'The sick value of the word, as claimed', bug.sick, {class: 'mono', maxlength: 16}), field('f-healthy', 'The healthy value, as claimed', bug.healthy, {class: 'mono', maxlength: 16}),
    field('f-cures', 'Cures claimed', bug.proof.cure.filter(one => one === 'h').length, {inputmode: 'numeric'}),
    list('f-verdict', 'The verdict', [['found', 'found'], ['refused', 'refused'], ['not-found', 'not found']], bug.verdict),
    field('f-gone', 'Leave out the copy with this number (empty: none)', '', {inputmode: 'numeric', placeholder: 'such as 50'}),
    list('f-trials', 'and the claimed number of copies', [['', 'stays as it is'], ['less', 'is made to fit']], ''),
    field('f-turn', 'Change how the copy with this number ended', '', {inputmode: 'numeric', placeholder: 'such as 60'}),
    list('f-to', 'to', [['healthy', 'healthy'], ['sick', 'sick'], ['void', 'said nothing'], ['again', 'its Linux had started again']], 'healthy'),
    make('div', {class: 'buttons'}, make('button', {class: 'main', type: 'submit'}, 'Check this record'), make('button', {type: 'button', onclick: fool_form}, 'Back to the real record')));
  $('fool-answer').className = 'answer';
  $('fool-answer').replaceChildren(make('p', {}, 'Check the record as it is first, or change something at once.'));
}

function script(source) {
  return new Promise((good, bad) => document.head.append(make('script', {src: source, onload: good, onerror: () => bad(new Error(`${source} is missing`))})));
}

const bytes = text => Uint8Array.from(atob(text), one => one.charCodeAt(0));
let program = null;
const unpacked = {};

async function files_of(which) {
  if (!unpacked[which]) {
    if (!RECORDS[which]) await script(`made/record-${which}.js`);
    const files = {};
    for (const [one, {gz, text}] of Object.entries(RECORDS[which])) files[one] = text ?? await new Response(new Blob([bytes(gz)]).stream().pipeThrough(new DecompressionStream('gzip'))).text();
    unpacked[which] = files;
  }
  return {...unpacked[which]};
}

async function checker(files) {
  program ??= (await WebAssembly.instantiate(bytes(RECOUNT), {})).instance.exports;
  const write = new TextEncoder(), parts = Object.entries(files).flatMap(([one, text]) => { const data = write.encode(text); return [write.encode(`${one} ${data.length}\n`), data]; });
  const length = parts.reduce((sum, one) => sum + one.length, 0), from = program.room(length);
  let at = from;
  for (const one of parts) { new Uint8Array(program.memory.buffer).set(one, at); at += one.length; }
  const said = program.check_all(from, length), size = new DataView(program.memory.buffer).getUint32(said, true);
  return new TextDecoder().decode(new Uint8Array(program.memory.buffer, said + 4, size));
}

// Applies what the form says to the files, as somebody would who wants to make the record look better. Gives what was changed.
function spoil(files) {
  const claim = JSON.parse(files['certificate.json']), did = [], word = claim.words[0];
  const set = (now, next, text, act) => { if (String(now) !== String(next)) { act(); did.push(text); } };
  const value = id => $(id).value.trim();
  set(word.sick, value('f-sick'), 'the sick value', () => { word.sick = value('f-sick'); });
  set(word.healthy, value('f-healthy'), 'the healthy value', () => { word.healthy = value('f-healthy'); });
  set(claim.proof.cure[0], value('f-cures'), 'the number of cures', () => { claim.proof.cure[0] = Number(value('f-cures')); });
  set(claim.verdict, value('f-verdict'), 'the verdict', () => { claim.verdict = value('f-verdict'); });
  let lines = files['copies.jsonl'].trim().split('\n');
  const where = number => lines.findIndex(line => { const one = JSON.parse(line); return one.id === Number(number) && one.part !== 'control'; });
  const range_text = () => { const all = lines.map(line => JSON.parse(line)).filter(one => one.part !== 'control').map(one => one.id); return `The copies have the numbers ${Math.min(...all)} to ${Math.max(...all)}.`; };
  if (value('f-turn')) {
    const at = where(value('f-turn'));
    if (at < 0) return {wrong: `There is no copy ${value('f-turn')}. ${range_text()}`};
    const one = JSON.parse(lines[at]);
    if (value('f-to') === 'again') one.start_id = '7fffdeadb000'; else one.outcome = value('f-to');
    if (JSON.stringify(one) !== JSON.stringify(JSON.parse(lines[at]))) did.push(`copy ${value('f-turn')}, which was "${JSON.parse(lines[at]).outcome}"`);
    lines[at] = JSON.stringify(one);
  }
  if (value('f-gone')) {
    const at = where(value('f-gone'));
    if (at < 0) return {wrong: `There is no copy ${value('f-gone')}. ${range_text()}`};
    const gone = JSON.parse(lines[at]);
    lines.splice(at, 1);
    did.push(`copy ${value('f-gone')} is left out, which was "${gone.outcome}"`);
    if (value('f-trials')) { claim.trials -= 1; claim.void -= gone.outcome === 'void' ? 1 : 0; did.push('the number of copies'); }
  }
  files['copies.jsonl'] = lines.join('\n');
  files['certificate.json'] = JSON.stringify(claim);
  return {did};
}

$('fool').addEventListener('submit', async event => {
  event.preventDefault();
  const box = $('fool-answer');
  box.className = 'answer';
  box.replaceChildren(make('p', {}, 'Reading the record…'));
  try {
    const files = await files_of(name), {did, wrong} = spoil(files);
    if (wrong) { box.replaceChildren(make('p', {}, wrong)); return; }
    const lines = (await checker(files)).split('\n');
    const bad = lines.filter(line => line.startsWith('WRONG')).map(line => line.slice(7)), good = lines.filter(line => line.startsWith('right')).map(line => line.slice(7));
    const notes = lines.filter(line => line.startsWith('note')).map(line => line.slice(7));
    const unknown = lines.filter(line => line.startsWith('  - ')).map(line => line.slice(4));
    box.className = `answer ${bad.length ? 's' : 'h'}`;
    box.replaceChildren(
      make('p', {}, make('b', {}, bad.length ? (did.length ? 'It noticed.' : 'The record does not hold.') : did.length ? 'You got away with it.' : 'The real record holds.')),
      make('p', {}, did.length ? `You changed: ${did.join('; ')}.` : 'Nothing was changed.'),
      make('ul', {class: 'lines'}, ...bad.map(line => make('li', {class: 'wrong'}, line))),
      ...notes.map(line => make('p', {class: 'small-text'}, `${line}. The same checker looks at them too when you run it yourself.`)),
      make('details', {}, make('summary', {}, `${good.length} statements hold`), make('ul', {class: 'lines'}, ...good.map(line => make('li', {}, line)))),
      make('details', {}, make('summary', {}, 'What the checker says it cannot know'), make('ul', {class: 'facts'}, ...unknown.map(line => make('li', {}, line)))));
  } catch (why) {
    box.replaceChildren(make('p', {}, `The checker could not run here: ${why.message}`));
  }
});

// ---- the records ----

function raw() {
  const link = (to, text) => make('a', {href: to}, text), folder = `../records/${name}/`;
  $('raw').replaceChildren(
    make('li', {}, link(folder + 'words.txt.xz', 'words.txt.xz'), `: the ${count(bug.words)} words that differ, each with both values`),
    make('li', {}, link(folder + 'copies.jsonl.xz', 'copies.jsonl.xz'), `: all ${bug.trials} copies of the search and the proof, with what was put in and what came out`),
    make('li', {}, link(folder + 'more.jsonl.xz', 'more.jsonl.xz'), `: ${count(bug.besides)} copies more, which were started so that you can search here`),
    make('li', {}, link(folder + 'certificate.json', 'certificate.json'), ': what Splinter claims'),
    make('li', {}, link(folder + 'heal.json', 'heal.json'), ': the running machine before and after its heal'),
    make('li', {}, link(folder + 'again.json', 'again.json'), ': the second question of the checker, copy by copy'),
    make('li', {}, 'The heals that were cut off: ', ...['order', 'chain'].flatMap(part => Object.keys(DATA.cuts[part]).flatMap(who => [link(`../cut/results/${part}-${who}.json`, `${part}-${who}`), ', '])), link('../cut/results/broken.json', 'the ones made wrong on purpose')),
    make('li', {}, link('../recount/recount.rs', 'recount.rs'), ': the checker, the same program that runs on this page'));
}

$('start').addEventListener('click', start);
$('clear').addEventListener('click', () => { chosen.clear(); draw(); });
$('show').addEventListener('change', draw);
$('reveal').addEventListener('click', reveal);
addEventListener('resize', strip);
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', strip);
choose('envoy');
cut_part();
broken_part();
