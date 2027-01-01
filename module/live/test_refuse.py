#!/usr/bin/env python3
"""Loads brains that do not fit, which must all be refused, and tries to take out a brain that is in play.

usage: sudo python3 module/live/test_refuse.py FOLDER     the folder of build.sh, with its module loaded. It needs no machine"""
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import swap  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.environ.get('SOURCE', '/usr/src/virtax-host-0.1.28')
# Each is a brain of the same source with one thing changed: its name, the file, what is there, what it becomes, and what the module must name.
BRAINS = (
    ('a region with one more field', 'host.c', r'^(struct Region_\d+ \{\n)(?s:(.*?\n\};\nzig_static_assert\(sizeof\(struct Region_\d+\) == ))168 ',
     r'\1 uint64_t more;\n\g<2>176 ', 'Region.'),
    ('a layer with two counts in each other\'s place', 'host.c', r'^ uint32_t merging;\n uint32_t under;\n', ' uint32_t under;\n uint32_t merging;\n', 'Layer.'),
    ('a field that grew', 'c/memory.c', r'^(struct virtax_taken \{\n\tvoid \*memory;\n)\tbool open;', r'\1\tu32 open;', 'virtax_taken.'),
    ('other rules, the same records', 'c/layout.h', r'^#define VIRTAX_RULES \d+', '#define VIRTAX_RULES 999', 'made for another shell'),
    ('another ABI', 'c/abi.h', r'^#define VIRTAX_ABI \d+', '#define VIRTAX_ABI 999', 'made for another shell'),
)
failures = []


def check(what, good, more=''):
    print('ok  ' if good else 'FAIL', what, more, flush=True)
    if not good:
        failures.append(what)


def run(*command):
    return subprocess.run(command, capture_output=True, text=True)


def module_says():
    return [line.split('virtax_host: ', 1)[1] for line in run('dmesg').stdout.splitlines() if 'virtax_host: refused' in line]


def build(host, to, number, file, old, new):
    """Changes the source before the split, or the brain after it when only our own files have the text."""
    source, out, name = f'{to}/source{number}', f'{to}/odd{number}', f'virtax_brain_odd{number}'
    subprocess.run(['cp', '-r', SOURCE, source], check=True)
    ours = file == 'c/layout.h'
    if not ours:
        change(f'{source}/{file}', old, new)
    subprocess.run([sys.executable, f'{HERE}/split.py', source, out, 'brain', name], check=True)
    if ours:
        change(f'{out}/{file}', old, new)
    made = run('make', '-s', '-C', out, f'SYMBOLS={host}/Module.symvers')
    if made.returncode:
        sys.exit(f'refuse: {name} does not build\n{made.stderr[-2000:]}')
    return f'{out}/{name}.ko', name


def change(path, old, new):
    with open(path) as file:
        text, times = re.subn(old, new, file.read(), flags=re.M)
    assert times == 1, f'{path}: {old} is there {times} times'
    with open(path, 'w') as file:
        file.write(text)


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__.split('\n\n')[1])
    folder = os.path.abspath(sys.argv[1])
    before = swap.read('brain'), swap.read('swaps')
    with tempfile.TemporaryDirectory() as to:
        for number, (what, *how, named) in enumerate(BRAINS):
            file, name = build(f'{folder}/host', to, number, *how)
            refused, said = int(swap.read('refused')), len(module_says())
            loaded = run('insmod', file)
            new = module_says()[said:]
            check(f'refused: {what}', loaded.returncode != 0 and not os.path.exists(f'/sys/module/{name}') and int(swap.read('refused')) == refused + 1
                  and len(new) == 1 and named in new[0], ' '.join(new) or loaded.stderr.strip())
            try:
                swap.write('brain', name)
                check('and it cannot be ordered', False)
            except OSError as error:
                check('and it cannot be ordered', isinstance(error, FileNotFoundError), str(error))
    with tempfile.TemporaryDirectory() as to:      # a part that somebody added to virtax's module
        subprocess.run(['cp', '-r', SOURCE, f'{to}/more'], check=True)
        change(f'{to}/more/Kbuild', r' c/away\.o', ' c/away.o c/more.o')
        ran = run(sys.executable, f'{HERE}/split.py', f'{to}/more', f'{to}/out', 'brain', 'virtax_brain_more')
        check('source with a part that is not known here is not split, and nothing is left out without a word', ran.returncode != 0 and 'c/more.o' in ran.stderr, ran.stderr.strip()[-90:])
    check('the brain is the same and no swap was made', (swap.read('brain'), swap.read('swaps')) == before)

    brain = 'virtax_brain_a'
    if not os.path.exists(f'/sys/module/{brain}'):
        swap.load(f'{folder}/a/{brain}.ko')
    swap.to(brain)
    check('the current brain cannot be taken out', 'in use' in swap.unload(brain) and swap.read('brain') == brain)
    swap.write('trial_ms', 60000)
    swap.to(swap.BUILT_IN)
    check('nor the old one while the new one is on trial', 'in use' in swap.unload(brain) and swap.read('state') == 'trial')
    swap.confirm()
    swap.write('trial_ms', 0)
    said = swap.unload(brain)
    check('once the swap is over it can', not said and not os.path.exists(f'/sys/module/{brain}'), said)
    print(f'refuse: {len(failures)} checks failed' if failures else 'refuse: all right')
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
