#!/usr/bin/env python3
"""A program that the search was never run on, with faults that a seed draws. The protocol is in docs/results/blind.md.

usage: proof/run.sh proof/blind.py FOLDER --smoke      only starts the machine and tries the health check: no fault is drawn, nothing is searched
       proof/run.sh proof/blind.py FOLDER --part 1     draws the fault of server 1 of 8, then `splinter find` and heal
The seed is the first 8 hex digits of the commit that runs. --seed is for a run again after the test itself crashed.
FOLDER is what the workflow gives to every test. It is not used here.

A fault that is not solved is a result, not an error."""
import argparse
import itertools
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'memcached'))
from memcached_machine import changed, draws, health, lasts, make, plant, tool, variables
from splinter_mix import Copy, Failed, capture, end, vx, waited

SPLINTER = os.path.join(HERE, '..', 'splinter')
CHECK = os.path.join(HERE, '..', 'memcached', 'health_memcached.py')
PARTS = 8
DRAWING = 10 * 60      # seconds until no more faults are drawn
FINDING = 30 * 60      # seconds that `splinter find` may take
started = time.monotonic()


def say(*words):
    print(f'{time.monotonic() - started:5.0f} s', *words, flush=True)


def commit():
    """The commit that runs."""
    return subprocess.run(['git', '-c', 'safe.directory=*', '-C', HERE, 'rev-parse', 'HEAD'], capture_output=True, text=True, check=True).stdout.strip()


def remove(point):
    vx('point', 'remove', point)


def draw(machine, seed, part, at_once):
    """The first fault of this server that lasts, and what came of all that were tried. None when the time is over."""
    listed = variables(machine)
    say(f'{len(listed)} variables of memcached can be written, {sum(size for *_, size in listed)} bytes')
    asked, numbers, seen = draws(listed, seed, part, PARTS), itertools.count(1), {}
    point, until = capture(machine, 'blind-draw'), time.monotonic() + DRAWING
    try:
        while time.monotonic() < until:
            faults = []
            while len(faults) < at_once:
                (name, at, _), offset, size, change = next(asked)
                old = bytes.fromhex(tool(machine, 'peek', at + offset, size) or '')
                if len(old) != size:
                    raise Failed(f'{name}+{offset:#x} could not be read')
                new = changed(old, change)
                if new != old:
                    faults.append({'draw': next(numbers), 'variable': f'{name}+{offset:#x}', 'at': at + offset,
                                   'old': old.hex(), 'new': new.hex(), 'change': change[0]})
            with ThreadPoolExecutor(at_once) as pool:
                outcomes = list(pool.map(lambda fault: lasts(point, fault, f'blind-draw-{fault["draw"]}'), faults))
            for fault, outcome in zip(faults, outcomes):
                seen[outcome] = seen.get(outcome, 0) + 1
                say(f'  draw {fault["draw"]}: {fault["variable"]} {fault["old"]} -> {fault["new"]} ({fault["change"]}): {outcome}')
            if 'sick' in outcomes:
                return faults[outcomes.index('sick')], seen
        return None, seen
    finally:
        remove(point)


def pair(machine, fault):
    """The machine captured right before the fault and right after it."""
    if not waited(lambda: health(machine)[0] == 'healthy', 10):
        raise Failed('the machine is not healthy before the fault')
    healthy = capture(machine, 'blind-healthy')
    plant(machine, fault)
    time.sleep(1)
    outcome, why = health(machine)
    say(f'planted in the running machine: {outcome} {why}')
    if outcome != 'sick':
        remove(healthy)
        return []
    return [healthy, capture(machine, 'blind-sick')]


def find(points, paper):
    """Runs `splinter find` with the options of faults/try_fault.py. False when it had to be stopped."""
    program = subprocess.Popen([sys.executable, SPLINTER, 'find', *points, '--health', CHECK, '--case', 'blind', '--out', paper,
                                '--parallel', '4', '--limit', '8', '--most', '2000'], start_new_session=True)
    try:
        program.wait(FINDING)
        return True
    except subprocess.TimeoutExpired:
        os.killpg(program.pid, signal.SIGINT)      # as Ctrl-C would: it removes its copies
        try:
            program.wait(150)
        except subprocess.TimeoutExpired:
            os.killpg(program.pid, signal.SIGKILL)
            program.wait()
        return False


def judged(machine, certificate, in_time, before, paper, folder):
    """healed, refused or not solved, as docs/results/blind.md says. Only what the proof holds for is given to the machine."""
    if not certificate:
        return {'result': 'not solved', 'why': 'the search ended without an answer' if in_time else f'stopped after {FINDING // 60} minutes'}
    if certificate['verdict'] == 'not-found':
        return {'result': 'not solved', 'why': f'no cure among {certificate["trials"]} machines'}
    cure = {'cure': kind(len(certificate['words']))}
    if certificate['verdict'] != 'found':
        return {'result': 'refused', 'why': 'the proof does not hold every time', **cure}
    if subprocess.run([sys.executable, SPLINTER, 'heal', machine, '--certificate', paper, '--health', CHECK, '--undo', f'{folder}/undo.json']).returncode:
        return {'result': 'refused', 'why': 'splinter heal did not heal the running machine', **cure}
    looks = [health(machine)[0] for _ in range(10)]
    same = bool(before) and tool(machine, 'pid') == before
    good = looks == ['healthy'] * 10 and same
    return {'result': 'healed' if good else 'not solved', 'why': '' if good else f'after the heal: {looks}, the same process: {same}', **cure}


def kind(words):
    return 'one word' if words == 1 else f'{words} words'


def sealed(seed, part):
    """One fault, one search, one result."""
    result = {'seed': seed, 'server': part, 'result': 'no valid fault', 'why': 'none was drawn in time'}
    machine, points = make(f'blind-{os.getpid()}'), []
    try:
        fault, seen = draw(machine, seed, part, 4)
        result['draws'] = {'tried': sum(seen.values()), 'valid': seen.get('sick', 0), 'taken': fault and fault['draw'], 'outcomes': seen}
        if not fault:
            return result
        result['fault'] = fault
        size = len(fault['new']) // 2
        result['planted'] = kind((fault['at'] + size - 1) // 8 - fault['at'] // 8 + 1)
        points += pair(machine, fault)
        if not points:
            result['why'] = 'the running machine did not get sick'
            return result
        before, began = tool(machine, 'pid'), time.monotonic()
        with tempfile.TemporaryDirectory() as folder:
            paper = f'{folder}/certificate.json'
            in_time = find(points, paper)
            result['search_seconds'] = round(time.monotonic() - began)
            if os.path.exists(paper):
                with open(paper) as file:
                    result['certificate'] = json.load(file)
            result.update(judged(machine, result.get('certificate'), in_time, before, paper, folder))
        return result
    finally:
        end(machine)
        for point in points:
            remove(point)
        result['seconds'] = round(time.monotonic() - started)


def smoke():
    """Whether the health check sees what it should. No fault is drawn and nothing is searched."""
    failures = []

    def check(what, good, more=''):
        say('ok  ' if good else 'FAIL', what, more)
        if not good:
            failures.append(what)

    machine, points = make('blind-smoke'), []
    try:
        seen = [health(machine) for _ in range(20)]
        check('a healthy machine is healthy, 20 of 20', seen == [('healthy', '')] * 20, [one for one in seen if one[0] != 'healthy'] or tool(machine, 'check'))
        points.append(capture(machine, 'blind-plain'))
        connections = next(at for name, at, _ in variables(machine) if name == 'settings') + 8      # settings.maxconns

        check('its limit of clients is where the test looks for it', tool(machine, 'peek', connections, 4) == '3c000000', tool(machine, 'peek', connections, 4))

        def after(name, what, wanted, order):
            with Copy(points[0], f'blind-{name}') as copy:
                check(f'{name}: a plain copy is healthy', health(copy.id, 8)[0] == 'healthy')
                order(copy.id)
                time.sleep(1)
                outcome, why = health(copy.id, 8)
                check(f'{name}: {what}: {wanted}', outcome == wanted, (outcome, why))

        def shell(words):
            return lambda id: subprocess.run(['vx', 'machine', 'exec', id, '--', 'bash', '-c', words], capture_output=True, stdin=subprocess.DEVNULL, timeout=20)
        after('full', 'memcached answers every new client with an error', 'sick', shell('setsid /srv/tool crowd >/dev/null 2>&1 </dev/null & sleep 2'))
        after('emptied', 'memcached works, and has lost what it held', 'sick',
              shell('exec 3<>/dev/tcp/127.0.0.1/11211; printf "flush_all\\r\\n" >&3; read -r -t 2 line <&3'))
        after('no-limit', 'memcached works, and lets everybody in', 'sick', lambda id: tool(id, 'poke', connections, '40420f00'))
        after('stopped', 'memcached is there, and does not answer', 'sick', shell('kill -STOP "$(/srv/tool pid | cut -d" " -f1)"'))
        after('dead', 'memcached is gone', 'void', shell('kill -9 "$(/srv/tool pid | cut -d" " -f1)"'))
    finally:
        end(machine)
        for point in points:
            remove(point)
    say(f'{len(failures)} failed: {failures}' if failures else 'all good')
    return bool(failures)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('folder', nargs='?')
    parser.add_argument('--smoke', action='store_true')
    parser.add_argument('--seed', default='')
    parser.add_argument('--part', type=int, choices=range(1, PARTS + 1))
    options = parser.parse_args()
    if options.smoke:
        return smoke()
    if not options.part:
        parser.error('give --smoke or --part')
    print('RESULT', json.dumps(sealed(options.seed or commit()[:8], options.part)), flush=True)
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Failed as failed:
        sys.exit(f'blind: {failed}')
