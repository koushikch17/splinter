// Guest memory as a map: 512 pages of 4 KiB in a row, so a row is 2 MiB and 256 rows are 512 MiB.
const ROW = 512, ROWS = 256, COLORS = {none: '#e9ede9', hot: '#ffb000', s: '#c04f34', v: '#7c857f', h: '#4bcb9f', sick: '#ff8060'};

export function makeField(canvas, bug, tile) {
  const pen = canvas.getContext('2d'), home = Math.floor(bug.at / 4096), whole = {x: ROW / 2, y: ROWS / 2, zoom: 1};
  const clean = {cam: whole, shown: 1, marks: [], ring: false, to: null, color: 'none'};
  let state = clean, wide = 0, high = 0;

  function fit() {
    const ratio = devicePixelRatio || 1;
    [wide, high] = [canvas.clientWidth, canvas.clientHeight];
    canvas.width = wide * ratio;
    canvas.height = high * ratio;
    pen.setTransform(ratio, 0, 0, ratio, 0, 0);
    draw();
  }

  const place = page => {
    const cell = wide / ROW * state.cam.zoom;
    return [(page % ROW - state.cam.x) * cell + wide / 2, (Math.floor(page / ROW) - state.cam.y) * cell + high / 2, cell];
  };

  function grid() {
    const [left, top, cell] = place(0), lines = cell > 8 ? 1 : 32;
    pen.fillStyle = '#ffffff12';
    for (let row = 0; row <= ROWS; row += lines) pen.fillRect(0, top + row * cell, wide, 1);
    for (let col = 0; col <= ROW; col += lines) pen.fillRect(left + col * cell, 0, 1, high);
  }

  function pages() {
    const least = wide > 500 ? 3 : 2;
    bug.order.forEach(([page, words], n) => {
      if (Math.floor(page / ROW) > state.shown * ROWS) return;
      const [x, y, cell] = place(page), size = Math.max(least, cell - 2), mark = state.marks[Math.floor(n / tile)];
      if (x < -cell || x > wide || y < -cell || y > high) return;
      const more = (mark === 'hot' || mark === 'h') && cell < 8 ? 2 : 0;
      pen.fillStyle = COLORS[mark || state.color];
      pen.fillRect(x - more, y - more, size + 2 * more, size + 2 * more);
      if (cell < 26) return;
      pen.fillStyle = mark === 'v' ? '#fff' : '#121413';
      pen.font = '600 14px ui-monospace, Consolas, monospace';
      pen.textAlign = 'center';
      pen.fillText(words, x + size / 2, y + size / 2 + 5);
    });
  }

  function pointer() {
    const [x, y, cell] = place(home), mid = cell / 2;
    pen.strokeStyle = pen.fillStyle = COLORS.hot;
    pen.lineWidth = 2;
    pen.beginPath();
    pen.arc(x + mid, y + mid, 11, 0, 7);
    if (state.to) {
      const box = state.to.getBoundingClientRect(), here = canvas.getBoundingClientRect();
      const end = [box.left - here.left + 1, Math.min(high, box.top - here.top + 1)], far = Math.hypot(end[0] - x, end[1] - y);
      pen.moveTo(x + mid + (end[0] - x) / far * 11, y + mid + (end[1] - y) / far * 11);
      pen.lineTo(...end);
    }
    pen.stroke();
    pen.fillRect(x + mid - 3, y + mid - 3, 6, 6);
  }

  function draw() {
    pen.clearRect(0, 0, wide, high);
    grid();
    pages();
    if (state.shown < 1) { pen.fillStyle = COLORS.hot; pen.fillRect(0, state.shown * high, wide, 2); }
    if (state.ring) pointer();
  }

  new ResizeObserver(fit).observe(canvas);
  fit();
  return {
    whole,
    reset(change) { state = {...clean, marks: [], ...change}; draw(); },
    set(change) { state = {...state, ...change}; draw(); },
    mark(block, value) { state.marks[block] = value; draw(); },
    // The view that holds the pages of one block, in the upper part of the map.
    near(block) {
      const some = bug.order.slice(block * tile, block * tile + tile).map(one => one[0]), from = some[0] % ROW, to = some.at(-1) % ROW;
      const zoom = ROW / (to - from + 4);
      return {x: (from + to + 1) / 2, y: Math.floor(some[0] / ROW) + .5 + ROWS / zoom * .3, zoom};
    },
  };
}
