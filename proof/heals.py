#!/usr/bin/env python3
"""Sets off Envoy's bug and heals it again and again on a busy server, and shows each word that was not what the heal expected.

In the long run one heal of 37 was refused: in the fresh copy the word changed between the point and the heal. This looks for what changes it.
What we expect: our client holds a connection through `vx machine exec`. In the copy that command has lost its other end. If it ends before the heal,
Envoy counts one less, so the word must be one lower than expected. With --alone there is no such client, and no heal should be refused.

usage: proof/run.sh proof/heals.py FOLDER [--minutes 25] [--alone]     (virtax's programs must have our changes)"""
import argparse
import os
import subprocess
import sys
import time
from collections import Counter

import attached  # noqa: F401  first: it sets where the other folders are
from common import check, failures
from long import Envoy

sys.path.insert(1, os.path.join(attached.ROOT, 'heal'))
import safe_heal  # noqa: E402

CONFLICTS = []


class Shown:
    """subprocess for safe_heal.py, that keeps what vx says of a word that differs."""
    def __getattr__(self, name):
        return getattr(subprocess, name)

    def run(self, command, **options):
        ran = subprocess.run(command, **options)
        if 'heal' in command and ran.returncode == safe_heal.CONFLICT:
            CONFLICTS.append((ran.stderr + ran.stdout).strip()[-600:])
            print('     not what was expected:', command[-3:], CONFLICTS[-1], flush=True)
        return ran


def main():
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument('folder')
    options.add_argument('--minutes', type=float, default=25)
    options.add_argument('--alone', action='store_true')
    options = options.parse_args()
    safe_heal.subprocess = Shown()
    whole = safe_heal.options_of
    envoy, heals, began = Envoy(), 0, 0
    safe_heal.options_of = lambda words: whole(words + ['--watch', '0.2'])
    busy = [subprocess.Popen(['python3', '-c', 'while True: pass']) for _ in range(os.cpu_count())]
    try:
        check('Splinter finds the word', bool(envoy.search()))
        if options.alone:
            check('the client ends', envoy.client.ended(), envoy.client.wrong)
        until = time.monotonic() + options.minutes * 60
        while time.monotonic() < until and not failures:
            began += 1
            said = envoy.heal(f'proof-heals-{began}-')
            heals += not said
            if said:
                check('healed', False, said)
        print(f'     {began} times the bug, {heals} healed, {len(envoy.refused)} refused and asked again: {dict(Counter(envoy.refused))}; {len(CONFLICTS)} words not as expected', flush=True)
        check('Envoy was healed each time', heals == began > 0, f'{heals} of {began}')
    finally:
        for each in busy:
            each.kill()
        envoy.end()
    print('heals: all good' if not failures else 'heals: FAILED', flush=True)
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
