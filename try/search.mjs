// Splinter's way to look for the words that keep a machine sick, in short. The whole one is in search/search.py.
// `trial(numbers, base)` starts a copy of the machine `base` with the other machine's values of these words.

// A number that is most likely an address, of Linux itself or of a program. Most machines die of a wrong one.
const address = value => (value >= 0xb0000000 && value < 0xc8000000) || (value >= 0x08048000 && value < 0x0c000000);

// The words of 4 bytes in which two memories differ, without addresses: where, and both values.
export function differing(healthy, sick) {
  const one = new Uint32Array(healthy.buffer), other = new Uint32Array(sick.buffer), found = {at: [], healthy: [], sick: []};
  for (let n = 0; n < one.length; n++) if (one[n] !== other[n] && !address(one[n]) && !address(other[n])) { found.at.push(n * 4); found.healthy.push(one[n]); found.sick.push(other[n]); }
  return found;
}

// Page by page. Pages of which more than half is new come last: they are mostly data that was just written.
export function pagesOf(at) {
  const pages = new Map();
  at.forEach((where, n) => { const page = where >>> 12; pages.has(page) ? pages.get(page).push(n) : pages.set(page, [n]); });
  const all = [...pages.values()];
  return [...all.filter(page => page.length <= 512), ...all.filter(page => page.length > 512)];
}

const halves = words => [words.slice(0, words.length >> 1), words.slice(words.length >> 1)];

// Asks for several groups at once, and gives the first that cures, and those to ask again in halves: the machine died, or it
// is sick in another way than before. Then a cure may be hidden behind another old value.
async function round(groups, trial, atOnce, over, cleared = () => {}) {
  const died = [];
  let cured = null, next = 0;
  await Promise.all(Array.from({length: atOnce}, async () => {
    while (!cured && next < groups.length && !over()) {
      const group = groups[next++], came = await trial(group, 'sick');
      if (came === 'healthy') cured = cured || group;
      if (came !== 'sick' && came !== 'healthy' && group.length > 1) died.push(group); else if (came !== 'healthy') cleared(group);
    }
  }));
  return {cured, died};
}

// `over` says when to give up. `say` is told which words are cleared, and, once one group cures, which are left.
export async function search(at, trial, atOnce, over = () => false, say = () => {}) {
  let groups = pagesOf(at); // page by page: a few pages kill a copy, and would hide a cure in the same group
  while (groups.length && !over()) {
    const {cured, died} = await round(groups, trial, atOnce, over, group => say('cleared', group));
    if (cured) return shrink(cured, trial, atOnce, over, say);
    groups = died.flatMap(halves);
  }
  return null;
}

// Leaves out part after part, as long as the rest still cures.
async function shrink(words, trial, atOnce, over, say) {
  let parts = 2;
  while (words.length > 1) {
    if (over()) return null;
    say('left', words);
    const size = Math.ceil(words.length / parts), cut = [];
    for (let n = 0; n < words.length; n += size) cut.push(words.slice(n, n + size));
    const tries = parts === 2 ? cut : cut.map(part => words.filter(word => !part.includes(word)));
    const {cured} = await round(tries, trial, atOnce, over);
    if (cured) { words = cured; parts = 2; } else if (size === 1) break; else parts = Math.min(words.length, parts * 2);
  }
  return words;
}

// Both ways: the healthy values cure the sick machine each time, and the sick ones break the healthy machine each time.
export async function proof(words, trial, atOnce, times = 8) {
  const came = {cures: 0, breaks: 0}, left = [];
  for (let n = 0; n < times; n++) left.push(['cures', 'sick', 'healthy'], ['breaks', 'healthy', 'sick']);
  await Promise.all(Array.from({length: atOnce}, async () => {
    for (let one; (one = left.pop());) if (await trial(words, one[1]) === one[2]) came[one[0]]++;
  }));
  return {...came, times, holds: came.cures === times && came.breaks === times};
}
