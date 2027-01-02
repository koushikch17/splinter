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

export function pagesOf(at) {
  const pages = new Map();
  at.forEach((where, n) => { const page = where >>> 12; pages.has(page) ? pages.get(page).push(n) : pages.set(page, [n]); });
  return [...pages.values()];
}

const halves = words => [words.slice(0, words.length >> 1), words.slice(words.length >> 1)];

// Asks for several groups at once, and gives the first that cures, and those that say nothing because the machine died.
async function round(groups, trial, atOnce, harmless = () => {}) {
  const died = [];
  let cured = null, next = 0;
  await Promise.all(Array.from({length: atOnce}, async () => {
    while (!cured && next < groups.length) {
      const group = groups[next++], came = await trial(group, 'sick');
      if (came === 'healthy') cured = cured || group;
      if (came === 'void' && group.length > 1) died.push(group); else if (came !== 'healthy') harmless(group.length);
    }
  }));
  return {cured, died};
}

// `say` is told how many words are still suspects.
export async function search(at, trial, atOnce, most = 600, say = () => {}) {
  const pages = pagesOf(at);
  let groups = [], count = 0, left = at.length;
  const counted = (words, base) => { count++; return trial(words, base); };
  for (let n = 0; n < pages.length; n += 4) groups.push(pages.slice(n, n + 4).flat());
  while (groups.length && count < most) {
    const {cured, died} = await round(groups, counted, atOnce, gone => { left -= gone; say(left); });
    if (cured) return shrink(cured, counted, atOnce, say);
    groups = died.flatMap(halves);
  }
  return null;
}

// Leaves out part after part, as long as the rest still cures.
async function shrink(words, trial, atOnce, say) {
  let parts = 2;
  while (words.length > 1) {
    say(words.length);
    const size = Math.ceil(words.length / parts), cut = [];
    for (let n = 0; n < words.length; n += size) cut.push(words.slice(n, n + size));
    const tries = parts === 2 ? cut : cut.map(part => words.filter(word => !part.includes(word)));
    const {cured} = await round(tries, trial, atOnce);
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
