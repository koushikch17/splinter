// The screen of the running Linux: what it writes on its serial line, and what this page sends to it.
const KEPT = 300;
const COLOURS = [[/^accepted/, 'good'], [/^refused/, 'bad'], [/^error/, 'bad']];

export class Screen {
  constructor(place) {
    this.place = place;
    this.line = null;
    this.rest = '';
    this.escape = false;
  }

  // Letters from the machine, as they come. Colours and moves of the cursor are left out.
  hear(letter) {
    if (this.escape) { if (/[A-Za-z]/.test(letter)) this.escape = false; return; }
    if (letter === '\x1b') { this.escape = true; return; }
    if (letter === '\n') { this.end(); return; }
    if (letter < ' ' || letter === '<' || letter === '>') return;
    if (this.rest.length > 400) return;
    this.rest += letter;
    if (!this.line) this.line = this.add('');
    this.soon();
  }

  end() {
    this.rest = this.rest.replace(/^\d+ (?=accepted|refused|closed|done|error|\d)/, ''); // the number of the question
    if (!this.line) this.line = this.add('');
    this.paint();
    const kind = COLOURS.find(([start]) => start.test(this.rest));
    if (kind) this.line.className = kind[1];
    this.line = null;
    this.rest = '';
  }

  // What this page sent: the machine does not repeat it.
  sent(text) {
    if (this.line) this.end();
    this.add('> ' + text).className = 'sent';
  }

  add(text) {
    const line = document.createElement('div');
    line.textContent = text;
    this.place.append(line);
    while (this.place.childElementCount > KEPT) this.place.firstElementChild.remove();
    this.soon();
    return line;
  }
  paint() { if (this.line) this.line.textContent = this.rest; }
  soon() {
    if (this.waits) return;
    this.waits = true;
    setTimeout(() => { this.waits = false; this.paint(); this.place.scrollTop = this.place.scrollHeight; }, 30);
  }
}
