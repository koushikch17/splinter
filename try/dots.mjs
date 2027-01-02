// The picture of the search: one dot for each number that changed.
const COLOURS = {left: '--dot', testing: '--testing', cleared: '--cleared', found: '--wrong'};

export class Dots {
  constructor(canvas, count) {
    this.canvas = canvas;
    this.state = Array(count).fill('left');
    const ratio = devicePixelRatio || 1;
    const width = canvas.width = Math.round(canvas.clientWidth * ratio), height = canvas.height = Math.round(canvas.clientHeight * ratio);
    this.pen = canvas.getContext('2d');
    this.ratio = ratio;
    this.each = Math.max(1, Math.ceil(count * (4 * ratio) ** 2 / (width * height))); // numbers in one dot, so that a dot can be seen
    const dots = Math.ceil(count / this.each);
    this.size = Math.min(16 * ratio, Math.sqrt(width * height / dots));
    while (Math.ceil(dots / Math.floor(width / this.size)) * this.size > height) this.size *= 0.99;
    this.across = Math.floor(width / this.size);
    this.colours = {};
    for (const [name, from] of Object.entries(COLOURS)) { canvas.style.color = `var(${from})`; this.colours[name] = getComputedStyle(canvas).color; }
    this.set(this.state.keys(), 'left');
  }

  set(words, state) {
    const touched = new Set();
    for (const n of words) { this.state[n] = state; touched.add(Math.floor(n / this.each)); }
    for (const dot of touched) this.draw(dot);
  }
  // A dot is cleared when all its numbers are.
  draw(dot) {
    const {pen, size, across, each} = this, gap = Math.max(1, Math.round(size * 0.25)), states = this.state.slice(dot * each, (dot + 1) * each);
    const column = dot % across, row = Math.floor(dot / across), x = Math.round(column * size), y = Math.round(row * size);
    pen.fillStyle = this.colours[['found', 'testing', 'left', 'cleared'].find(state => states.includes(state))];
    pen.fillRect(x, y, Math.max(1, Math.round((column + 1) * size) - x - gap), Math.max(1, Math.round((row + 1) * size) - y - gap));
  }
  // Only these are still suspects.
  only(words) {
    const left = new Set(words);
    this.set([...this.state.keys()].filter(n => !left.has(n)), 'cleared');
    this.set(words, 'left');
  }
  get left() { return this.state.reduce((sum, state) => sum + (state !== 'cleared'), 0); }

  found(words) {
    this.only(words);
    this.set(words, 'found');
    const {pen, size, across} = this;
    pen.strokeStyle = this.colours.found;
    pen.lineWidth = 3 * this.ratio;
    for (const dot of new Set(words.map(n => Math.floor(n / this.each)))) { pen.beginPath(); pen.arc((dot % across + 0.4) * size, (Math.floor(dot / across) + 0.4) * size, 13 * this.ratio, 0, 7); pen.stroke(); }
  }
}
