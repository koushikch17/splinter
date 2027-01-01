#!/usr/bin/env python3
"""How many pages that machines share could be brought back from the private copies that the machines made of them?

A machine is filled and a point is taken: the parent. Eight copies of it then only read for 60 seconds, each in another
order and started a few seconds after the one before. All are stopped at one moment. For every page of the parent that
holds data we pretend that the page and its spare are lost, and give rebuild.py nothing but the page's checksum and the
copies that the machines own. The parent's page is only used to see whether the answer is right.

A page is a machine's own when it lies in another page frame than the shared one. Two more copies that did nothing show
where the shared ones lie. No failure is simulated in virtax here: this only counts.

usage: sudo -E env PATH=$PATH python3 measure/copies.py python|redis|postgres [--out FILE]     (after: . ~/splinter.env)"""
import argparse
import json
import os
import signal
import struct
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'mixed'))
from rebuild import PAGE, rebuilt, sum_of
from splinter_mix import Copy, Failed, capture, disk_from, end, memory_of, vx, waited

IMAGES = {'python': 'docker.io/library/python:3.13-slim', 'redis': 'docker.io/library/redis:7.4.2', 'postgres': 'docker.io/library/postgres:17'}
FIRST = 'until [ -e /srv/go ]; do sleep 0.2; done; exec /srv/run'
COPIES, IDLE, APART = 8, 2, 3
NOTHING = bytes(PAGE)


def inside(machine, command, wait=20):
    try:
        ran = subprocess.run(['vx', 'machine', 'exec', machine, '--', 'sh', '-c', command], capture_output=True, text=True,
                             errors='replace', stdin=subprocess.DEVNULL, timeout=wait)
    except subprocess.TimeoutExpired:
        return None
    return ran.stdout.strip() if ran.returncode == 0 else None


def make(load):
    machine = vx('machine', 'create', disk_from(IMAGES[load], f'copies-{load}'), '--name', f'copies-{load}', '--cpus', '1', '--memory', '512M',
                 '--user', '0', '--wait', '--command', 'sh', '--', '-c', FIRST, wait=60)['id']
    vx('machine', 'fs', 'write', machine, '/srv/run', '--input', os.path.join(HERE, 'machine', load), '--mode', '755')
    vx('machine', 'fs', 'write', machine, '/srv/go', '--input', '/dev/null')
    if not waited(lambda: inside(machine, 'test -e /srv/ready && echo yes') == 'yes', 180):
        raise Failed(f'the machine is not ready: {inside(machine, "ls -l /srv; df -h /; free -m; ps ax | tail")}')
    time.sleep(10)      # it rests
    return machine


def monitors():
    """The monitors that have a machine's memory mapped now: {process: [(from, to, offset)]}."""
    found = {}
    for process in filter(str.isdigit, os.listdir('/proc')):
        try:
            with open(f'/proc/{process}/maps') as file:
                lines = [line.split() for line in file if '/dev/virtax-memory' in line]
        except OSError:
            continue
        if lines:
            found[int(process)] = [(*(int(at, 16) for at in line[0].split('-')), int(line[2], 16)) for line in lines]
    return found


def frames(process, places):
    """Where every page of the machine's memory lies: {offset: (frame, address)}. All are read first, so that all are mapped."""
    found = {}
    with open(f'/proc/{process}/mem', 'rb', buffering=0) as memory, open(f'/proc/{process}/pagemap', 'rb') as file:
        for start, stop, offset in places:
            for at in range(start, stop, 1 << 20):
                memory.seek(at)
                memory.read(min(1 << 20, stop - at))
            file.seek(start // PAGE * 8)
            for number, (entry,) in enumerate(struct.iter_unpack('<Q', file.read((stop - start) // PAGE * 8))):
                if entry >> 63 and entry & ((1 << 55) - 1):
                    found[offset + number * PAGE] = (entry & ((1 << 55) - 1), start + number * PAGE)
    return found


def ours(maps):
    """Our ten monitors, the busiest first: those that share frames. virtax also keeps one ready, which shares none."""
    places = {process: {at: frame for at, (frame, _) in found.items()} for process, found in maps.items()}
    for process in sorted(places):      # one machine's memory can be mapped by two processes
        if any(other != process and len(places[other].items() ^ places[process].items()) < 200 for other in places):
            del places[process]
    maps = {process: maps[process] for process in places}
    often = Counter((at, frame) for found in maps.values() for at, (frame, _) in found.items())
    zeros = {frame for frame, times in Counter(frame for found in maps.values() for frame, _ in found.values()).items() if times > 1000}
    own = {}
    for process, found in maps.items():
        alone = sum(often[at, frame] == 1 for at, (frame, _) in found.items())
        if sum(often[at, frame] > 1 and frame not in zeros for at, (frame, _) in found.items()) > 1000:
            own[process] = alone
    print('     pages that nobody else has, by monitor:', sorted(own.values()), 'of', len(maps), 'monitors', flush=True)
    return sorted(own, key=own.get, reverse=True)


def started(point, name):
    copy = Copy(point, name, wait=30)
    if not copy.running:
        raise Failed(f'{name} does not run: {copy.why}')
    return copy


def own_pages(parent, maps, working):
    """For every page of the parent that holds data, the contents of the copies that lie in a frame of their own."""
    places = [at for at in range(0, len(parent), PAGE) if parent[at:at + PAGE] != NOTHING]
    own, unknown, mapped, agree = {at: [] for at in places}, 0, Counter(), Counter()
    files = {process: open(f'/proc/{process}/mem', 'rb', buffering=0) for process in maps}

    def content(process, address):
        files[process].seek(address)
        return files[process].read(PAGE)

    for at in places:
        (frame, often), = Counter(found[at][0] for found in maps.values() if at in found).most_common(1) or [(0, 0)]
        shared = frame if often > 1 else None
        if shared:
            process = next(one for one, found in maps.items() if at in found and found[at][0] == shared)
            agree[content(process, maps[process][at][1]) == parent[at:at + PAGE]] += 1
        for process in working:
            if at not in maps[process]:
                mapped['not mapped'] += 1
                continue
            here, address = maps[process][at]
            if here == shared:
                continue
            page = content(process, address)
            if shared is None and page == parent[at:at + PAGE]:
                unknown += 1      # it may be the shared one, which nobody else has mapped
                continue
            own[at].append((working.index(process), page))
    for file in files.values():
        file.close()
    return own, {'pages with data': len(places), 'shared pages equal to the parent': agree[True], 'not equal': agree[False],
                 'not mapped': mapped['not mapped'], 'not sure whose': unknown}


def tried(parent, own, count):
    """What becomes of every page of the parent when only the first `count` copies are there."""
    seen = Counter()
    for at, copies in own.items():
        mine = [page for which, page in copies if which < count]
        if not mine:
            seen['no copy'] += 1
            continue
        page, how = rebuilt(mine, sum_of(parent[at:at + PAGE]))
        seen['wrong' if page is not None and page != parent[at:at + PAGE] else how] += 1
    back = seen['same'] + seen['worked out']
    return {'copies': count, 'back': back, 'share': round(back / len(own), 4), **seen}


def measure(load):
    machine, points, copies = make(load), [], []
    try:
        points.append(capture(machine, f'copies-{load}'))
        parent = memory_of(points[0], 'copies-memory')
        vx('machine', 'stop', machine, '--force', '--wait')      # the point keeps the memory that is shared
        for which in range(COPIES):
            copies.append(started(points[0], f'copies-{load}-{which}'))
            inside(copies[-1].id, f'echo {which * 7919 + 1} >/srv/seed')
            time.sleep(APART)
        time.sleep(62)
        done = [inside(copy.id, 'cat /srv/done') for copy in copies]
        print('     what each copy has read:', done, flush=True)
        if not all(done):
            raise Failed('a copy did not finish its reading')
        copies += [started(points[0], f'copies-{load}-idle-{which}') for which in range(IDLE)]
        time.sleep(2)
        places = monitors()
        for process in places:
            os.kill(process, signal.SIGSTOP)
        try:
            return {'load': load, 'read': done, **counted(parent, places)}
        finally:
            for process in places:
                os.kill(process, signal.SIGCONT)
    finally:
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda copy: copy.end(), copies))
        end(machine)
        for point in points:
            vx('point', 'remove', point)


def counted(parent, places):
    maps = {process: frames(process, where) for process, where in places.items()}
    found = ours(maps)
    if len(found) != COPIES + IDLE:
        raise Failed(f'{len(found)} monitors share memory, and there should be {COPIES + IDLE}')
    maps, working = {process: maps[process] for process in found}, sorted(found[:COPIES])
    own, about = own_pages(parent, maps, working)
    about['own pages of each copy'] = [sum(any(one == which for one, _ in pages) for pages in own.values()) for which in range(COPIES)]
    about['of these still the same bytes'] = [sum(any(one == which and page == parent[at:at + PAGE] for one, page in pages) for at, pages in own.items())
                                              for which in range(COPIES)]
    return {**about, 'tries': [tried(parent, own, count) for count in (1, 2, 4, 8)]}


def main():
    options = argparse.ArgumentParser()
    options.add_argument('load', choices=IMAGES)
    options.add_argument('--out')
    options = options.parse_args()
    found = measure(options.load)
    for name, value in found.items():
        if name != 'tries':
            print(f'     {name}: {value}')
    for one in found['tries']:
        print('    ', one)
    last = found['tries'][-1]
    print(f'RESULT {options.load}: {last["back"]} of {found["pages with data"]} pages come back ({last["share"]:.1%}): {last.get("same", 0)} from a copy '
          f'with the same bytes, {last.get("worked out", 0)} worked out, {last.get("wrong", 0)} wrong')
    if options.out:
        with open(options.out, 'w') as file:
            json.dump(found, file, indent=1)
    return bool(last.get('wrong'))


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Failed as failed:
        sys.exit(f'copies: {failed}')
