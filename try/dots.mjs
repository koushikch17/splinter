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
    this.size = Math.min(14 * ratio, Math.sqrt(width * height / count));
    while (Math.ceil(count / Math.floor(width / this.size)) * this.size > height) this.size *= 0.99;
    this.across = Math.floor(width / this.size);
    this.colours = {};
    for (const [name, from] of Object.entries(COLOURS)) { canvas.style.color = `var(${from})`; this.colours[name] = getComputedStyle(canvas).color; }
    this.set(this.state.keys(), 'left');
  }

  set(words, state) {
    const {pen, size, across} = this, gap = Math.max(1, Math.round(size * 0.25));
    for (const n of words) {
      this.state[n] = state;
      const column = n % across, row = Math.floor(n / across), x = Math.round(column * size), y = Math.round(row * size);
      pen.fillStyle = this.colours[state]; // whole pixels, so that nothing of the old colour stays at the edges
      pen.fillRect(x, y, Math.max(1, Math.round((column + 1) * size) - x - gap), Math.max(1, Math.round((row + 1) * size) - y - gap));
    }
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
    for (const n of words) { pen.beginPath(); pen.arc((n % across + 0.4) * size, (Math.floor(n / across) + 0.4) * size, 13 * this.ratio, 0, 7); pen.stroke(); }
  }
}
