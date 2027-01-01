#!/usr/bin/env python3
"""Tests the search on a cure of several words that lie far apart, on a real virtax.

usage: sudo -E env PATH=$PATH python3 search/test_two_words.py [WORDS]     (after: . ~/splinter.env)

A machine prints a text that ends in AAAAAAAA (healthy) only while each of its files, two unless you ask for
more, holds AAAAAAAA. All are changed at once. No single word cures it: every file must be right again."""
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'mixed'))
from splinter_mix import Failed, capture, disk_from, end, vx

IMAGE = 'docker.io/library/busybox:1.37'
SPLINTER, CHECK = os.path.join(HERE, '..', 'splinter'), os.path.join(HERE, '..', 'mixed', 'health_planted.py')
PROGRAM = '''for n in {all}; do printf 'AAAAAAAA\\n' > /dev/shm/f$n; head -c 1000000 /dev/urandom > /dev/shm/between$n; done
id=$(head -c 8 /dev/urandom | od -An -tx1 | tr -d " \\n")
while :; do
    text=AAAAAAAA
    for n in {all}; do read -r part < /dev/shm/f$n; [ "$part" = AAAAAAAA ] || text=BBBBBBBB; done
    echo "FLAG$id....$text"; usleep 200000
done'''
SET = 'for n in {all}; do printf {letters} | dd of=/dev/shm/f$n bs=8 conv=notrunc 2>/dev/null; done'
GOOD, BAD = (int.from_bytes(letter * 8, 'little') for letter in (b'A', b'B'))
failures = []


def check(what, good, more=''):
    print('ok  ' if good else 'FAIL', what, more, flush=True)
    if not good:
        failures.append(what)


def main():
    started, count = time.monotonic(), int(sys.argv[1]) if len(sys.argv) > 1 else 2
    files = ' '.join(map(str, range(count)))
    source = vx('machine', 'create', disk_from(IMAGE, 'words-test'), '--name', 'words-test', '--cpus', '1', '--memory', '256M', '--wait',
                '--', 'sh', '-c', PROGRAM.replace('{all}', files))['id']
    points = []
    try:
        time.sleep(2)
        points.append(capture(source, 'words-healthy'))
        vx('machine', 'exec', source, '--', 'sh', '-c', SET.format(all=files, letters='B' * 8))
        time.sleep(1)
        points.append(capture(source, 'words-sick'))
        with tempfile.TemporaryDirectory() as folder:
            paper = f'{folder}/certificate.json'
            subprocess.run([sys.executable, SPLINTER, 'find', *points, '--health', CHECK, '--case', 'words', '--out', paper, '--limit', '5', '--parallel', '6'])
            with open(paper) as file:
                found = json.load(file)
            words = found['words']
            check(f'found, and the proof holds both ways, after {found["trials"]} machines', found['verdict'] == 'found', found['proof'])
            check(f'it is {count} words', len(words) == count, len(words))
            check('each goes from BBBBBBBB to AAAAAAAA', all((int(word['sick'], 16), int(word['healthy'], 16)) == (BAD, GOOD) for word in words))
            check('each is on a page of its own', len({word['at'] // 4096 for word in words}) == count, [hex(word['at']) for word in words])
            if found['verdict'] == 'found':
                healed = subprocess.run([sys.executable, SPLINTER, 'heal', source, '--certificate', paper, '--health', CHECK]).returncode == 0
                check('the running machine is healed with them', healed)
    finally:
        end(source)
        for point in points:
            vx('point', 'remove', point)
    print(f'{len(failures)} failed: {failures}' if failures else 'all good', f'in {time.monotonic() - started:.0f} s')
    return bool(failures)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Failed as failed:
        sys.exit(f'test_two_words: {failed}')
