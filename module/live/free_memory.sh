#!/bin/bash
# Does our module keep memory, or is it the server? Runs virtax's test removal::nothing_is_left_once_everything_is_removed again and
# again on one server, in turn on virtax's own module, on ours, and on ours beside swaps with every page looked at.
# Usage: module/live/free_memory.sh FOLDER [TURNS]     after load.sh FOLDER. It stops virtax: use a server you can spare.
# The test fails when Linux's MemFree is 256 MiB lower after its ninth round than after its second. MemFree leaves out the pages that each
# processor keeps for itself once they are given back (`count` in /proc/zoneinfo). So both are read here after each round.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
"$here/virtax_tests.sh" "$1" --ready
sudo PYTHONUNBUFFERED=1 python3 - "$here" "$(cd "$1" && pwd)" "${2:-10}" <<'P'
import atexit, os, re, statistics, subprocess, sys, time

here, folder, turns = sys.argv[1], sys.argv[2], int(sys.argv[3])
SAYS, TO, MIB = '/sys/module/virtax_host/parameters', f'{folder}/tests', 1 << 20
TEST, NOISE = 'removal::nothing_is_left_once_everything_is_removed', 'free memory does not shrink by more than its noise'
KINDS = ('own', 'ours', 'ours, swaps')
atexit.register(lambda: open(f'{TO}/stop', 'w').close())      # also when this ends early: no swap goes on
program, bad, seen = open(f'{TO}/test').read().strip(), [], {kind: [] for kind in KINDS}


def memory():
    """In MiB: free, kept by the processors, both, and Slab."""
    kept = sum(map(int, re.findall(r'^\s+count:\s+(\d+)', open('/proc/zoneinfo').read(), re.M))) * 4096 / MIB
    said = {line.split(':')[0]: int(line.split()[1]) / 1024 for line in open('/proc/meminfo')}
    return said['MemFree'], kept, said['MemFree'] + kept, said['Slab']


def settled():
    with open('/proc/sys/vm/drop_caches', 'w') as drop:
        drop.write('3')
    return memory()


def read(name):
    try:
        return open(f'{SAYS}/{name}').read().strip()
    except OSError:
        return '-'


def write(name, what):
    with open(f'{SAYS}/{name}', 'w') as file:
        file.write(what)


def unload():
    if os.path.exists(f'{SAYS}/brain'):
        if read('brain') != 'built-in':
            write('brain', 'built-in')
        until = time.monotonic() + 30
        while read('state') != 'idle' and time.monotonic() < until:
            time.sleep(0.05)
    for name in ('virtax_brain_a', 'virtax_brain_b', 'virtax_host'):
        if os.path.exists(f'/sys/module/{name}'):
            subprocess.run(['rmmod', name], check=True)


def load(kind):
    if kind == 'own':
        subprocess.run(['modprobe', 'virtax_host'], check=True)
        subprocess.run(['udevadm', 'settle'], check=True)
        assert not os.path.exists(f'{SAYS}/brain'), "this is not virtax's own module"
        return
    subprocess.run(['insmod', f'{folder}/host/virtax_host.ko'], check=True)
    subprocess.run(['udevadm', 'settle'], check=True)
    if kind == 'ours, swaps':
        for brain in 'ab':
            subprocess.run(['insmod', f'{folder}/{brain}/virtax_brain_{brain}.ko'], check=True)
        write('check_always', 'Y')


def once():
    """What the test said, and the memory as read right after each of its rounds from the third on."""
    after, said = [], []
    ran = subprocess.Popen([program, '--ignored', '--exact', TEST, '--nocapture', '--test-threads', '1'],
                           env={**os.environ, 'VIRTAX_TRY_QUIET': '1'}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for line in ran.stdout:
        if 'free memory is' in line:
            after.append(memory())
        said.append(line)
    ended, said = ran.wait(), ''.join(said)
    first, last = map(int, re.search(r'free memory (\d+) MiB after the second, (\d+) MiB after the last', said).groups())
    if ended and NOISE not in said or len(after) != 7:
        bad.append('the test failed in another way')
        print(said)
    return first - last, after


print(f'''MiB. fall: what the test measures, it fails from 256 on. Then the highest less the lowest of 7 rounds: of free memory, and of free memory
with what the processors keep. Then after the last round, and 2 s later.
turn kind         |  fall | free  both |  free  kept   both  slab | 2 s later: free  kept   both  slab | spare_pages alive layers''')
for turn in range(1, turns + 1):
    for kind in KINDS:
        unload()
        empty = settled()[2]
        load(kind)
        swaps = None
        if kind == 'ours, swaps':
            for name in ('stop', 'swapped'):
                if os.path.exists(f'{TO}/{name}'):
                    os.remove(f'{TO}/{name}')
            swaps = subprocess.Popen([f'{here}/swaps.sh', SAYS, TO])
        for _ in range(3):
            fall, after = once()
            time.sleep(2)
            later, ours = settled(), [read(name) for name in ('spare_pages', 'alive', 'layers')]
            free, both = ([row[which] for row in after] for which in (0, 2))
            row = fall, max(free) - min(free), max(both) - min(both)
            seen[kind].append(row)
            print(f'{turn:4} {kind:12} | {fall:5} | {row[1]:4.0f} {row[2]:5.0f} | ' + ' '.join(f'{value:5.0f}' for value in after[-1]) + ' |            '
                  + ' '.join(f'{value:5.0f}' for value in later) + ' | ' + ' '.join(ours))
            if any(value not in ('-', '0') for value in ours):
                bad.append(f'our module holds something after it: {ours}')
        if swaps:
            open(f'{TO}/stop', 'w').close()
            swaps.wait(30)
            print('     swaps done, undone, refused:', open(f'{TO}/swapped').read().strip())
        unload()
        gone = settled()[2] - empty
        seen[kind][-1] += (gone,)
        print(f'     {kind}: free and kept together, module out, against before it went in: {gone:+.0f}')
print('== all of them')
for kind, rows in seen.items():
    falls, gone = sorted(row[0] for row in rows), [row[3] for row in rows if len(row) > 3]
    print(f'{kind:12} {len(rows)} times: fall {falls[0]} to {falls[-1]}, median {statistics.median(falls):.0f}, over 256 in {sum(fall > 256 for fall in falls)}; '
          f'free memory goes up and down by {max(row[1] for row in rows):.0f} at most, with what the processors keep by {max(row[2] for row in rows):.0f}; '
          f'after {len(gone)} times in and out {sum(gone):+.0f} in all, {min(gone):+.0f} to {max(gone):+.0f}')
for what in sorted(set(bad)):
    print('FAIL', what)
sys.exit(bool(bad))
P
