#!/usr/bin/env python3
"""Splinter's heal while the module is attached: a healed word must outlive the failure of its page.

usage: proof/run.sh proof/attach_heal.py     (on a server with our programs and virtax's own module, as setup/install.sh leaves it)

It takes the module over first when nobody has, and then also gives it back.

1. A word of a running machine is healed. The write goes to a page of the machine's own, and the point below keeps the old one.
2. A point is taken and a copy started, so that the healed page is shared and gets its spare and its checksum.
3. That page fails and is overwritten. What is rebuilt must be the healed word, in the machine and in the copy."""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
import attached  # noqa: E402  first: it sets where modules are looked for
from common import check, counted, failures, inside, make, monitors, vx, waited, whole
from splinter_mix import Copy, capture, end, memory_of
from test_catch import PAGE, fail, frames

OWN = attached.PLACE + '/'
SICK, GOOD = b'SICKsick', b'GOODgood'
MARK = os.urandom(8).hex().encode()


def says(name, value=None):
    with open(OWN + name, 'r' if value is None else 'w') as file:
        return file.read().strip() if value is None else file.write(str(value))


def number(word):
    return f'{int.from_bytes(word, "little"):016x}'


def main():
    ours = not attached.loaded()
    machine, points, copy = make('attach-heal'), [], None
    try:
        inside(machine, f'printf {MARK.decode()}{SICK.decode()} >/m/word')
        points.append(capture(machine, 'attach-heal-before'))
        if ours:      # only now, as there is nothing to protect on a server with no machine
            attached.on()
        check('the repair is on', says('arm') == 'Y')
        memory = memory_of(points[0], 'attach-heal-memory')
        places = [at for at in range(0, len(memory), PAGE) if memory[at:at + 24] == MARK + SICK]
        check('the word is at the start of one page', len(places) == 1, [hex(at) for at in places])
        page = places[0]
        healed = subprocess.run(['vx', 'machine', 'heal', machine, f'{page + 16:#x}:{number(SICK)}:{number(GOOD)}'], capture_output=True, text=True)
        check('the heal is done', healed.returncode == 0, (healed.stdout + healed.stderr).strip()[-200:])
        check('the machine reads the healed word', inside(machine, 'cat /m/word') == (MARK + GOOD).decode())
        check('the point below still holds the old one', memory_of(points[0], 'attach-heal-memory')[page + 16:page + 24] == SICK)
        known = set(monitors())
        points.append(capture(machine, 'attach-heal-after'))
        copy = Copy(points[1], 'attach-heal-copy')
        check('a copy of the healed machine runs', copy.running and inside(copy.id, 'cat /m/word') == (MARK + GOOD).decode(), copy.why)
        inside(machine, 'cat /m/word')      # so that both have the page mapped
        check('every shared layer has its spares', waited(lambda: says('waiting') == '0' and int(says('layers')) > 0, 30), says('layers'))
        now = {process: frames(process, where).get(page, (0,))[0] for process, where in monitors().items()}
        held = [frame for process, frame in now.items() if frame and (process not in known or list(now.values()).count(frame) > 1)]
        check('both have the same page', len(held) >= 2 and len(set(held)) == 1, now)
        says('spoil', 1)
        before = int(says('mended'))
        answer = fail(held[0]) if held else None
        check('the page fails and is rebuilt', answer == 0 and int(says('mended')) == before + 1, answer)
        check('the healed word is still there, in both', all(inside(each, 'cat /m/word') == (MARK + GOOD).decode() for each in (machine, copy.id)))
        count = counted(machine)
        check('the machine never found a wrong byte', whole(machine) and count and count[1] == 0, count)
    finally:
        if os.path.isdir(OWN):
            says('spoil', 0)
        if copy:
            copy.end()
        end(machine)
        for point in points:
            vx('point', 'remove', point)
    demo = subprocess.run([sys.executable, os.path.join(HERE, '..', 'splinter'), 'demo'])
    check('Envoy is found, proved and healed while the module is attached', demo.returncode == 0)
    check('and it is still attached, with the repair on', os.path.isdir(OWN) and says('arm') == 'Y' and says('brain') != 'stock')
    if ours and not failures:
        check('it is given back', attached.off() > 0)
    print(f'{len(failures)} failed: {failures}' if failures else 'all good')
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
