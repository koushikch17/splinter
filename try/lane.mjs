// The connections in front of Envoy. A drawing: the recorded run only says whether new connections were served.
export function makeLane(canvas) {
  const pen = canvas.getContext('2d'), EVERY = 420, COME = 750, GO = 900;
  let healed = false, held = false, still = matchMedia('(prefers-reduced-motion: reduce)').matches, last = 0, wide = 0, high = 0;
  let clock = 6 * EVERY + 260;

  function fit() {
    const ratio = devicePixelRatio || 1;
    [wide, high] = [canvas.clientWidth, canvas.clientHeight];
    canvas.width = wide * ratio;
    canvas.height = high * ratio;
    pen.setTransform(ratio, 0, 0, ratio, 0, 0);
    draw();
  }

  function dot(x, y, size, alpha, hollow) {
    pen.globalAlpha = Math.max(0, alpha);
    pen.beginPath();
    pen.arc(x, y, size, 0, 7);
    pen.lineWidth = 2.5;
    if (hollow) pen.stroke(); else pen.fill();
  }

  // One new connection, some milliseconds after it set out: it reaches the door, then falls back or goes in.
  function visitor(number, age) {
    const top = 74 + (number * 37 % 5) * (high - 126) / 4, edge = wide - 7;
    if (age < COME) { dot(age / COME * edge, top, 6, 1); return; }
    const gone = (age - COME) / GO;
    if (healed) { if (gone < .25) dot(edge + gone * 30, top, 6, 1 - gone * 4); return; }
    if (gone < .16) { pen.globalAlpha = 1 - gone * 6; pen.fillRect(wide - 4, top - 15, 4, 30); }
    dot(edge - gone * wide * .62, top + gone * gone * 24, 6, 1 - gone, true);
  }

  function draw() {
    pen.clearRect(0, 0, wide, high);
    pen.fillStyle = pen.strokeStyle = '#fff';
    pen.globalAlpha = .75;
    pen.fillRect(0, 31, wide, 2);
    for (let n = 0; n < 2; n++) { const way = (clock / 1500 + n / 2) % 1; dot((n ? 1 - way : way) * wide, 32, 5, 1); }
    const newest = Math.floor(clock / EVERY);
    for (let n = Math.max(0, newest - 4); n <= newest; n++) visitor(n, clock - n * EVERY);
    pen.globalAlpha = 1;
  }

  function frame(now) {
    const passed = Math.min(50, now - last);
    last = now;
    if (!held && !still) { clock += passed; draw(); }
    requestAnimationFrame(frame);
  }

  new ResizeObserver(fit).observe(canvas);
  fit();
  requestAnimationFrame(frame);
  return {
    set(value) { healed = value; draw(); },
    hold(value) { held = value; },
    turn() { still = !still; return still; },
    get still() { return still; },
  };
}
