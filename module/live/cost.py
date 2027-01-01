#!/usr/bin/env python3
"""What the split costs: virtax's own measure of memory faults, on virtax's module as installed, on the shell, and with every page looked at.

usage: sudo python3 module/live/cost.py FOLDER TEST     TEST is virtax's built test program. virtax_tests.sh calls this when it is done.
It takes the module out and puts it back, again and again, so nothing of virtax may run."""
import collections
import math
import re
import statistics
import subprocess
import sys
import time

MEASURE = 'faults::faults_by_depth'
ROUNDS = 5
LEAST = 0.8      # of the speed of virtax's own module, over all measures
CHECK = '/sys/module/virtax_host/parameters/check_always'


def module(file):
    for _ in range(50):
        if subprocess.run(['rmmod', 'virtax_host'], capture_output=True).returncode == 0:
            break
        time.sleep(0.2)
    subprocess.run(['insmod', file], check=True)


def measured(test):
    said = subprocess.run([test, '--ignored', '--nocapture', '--exact', MEASURE], capture_output=True, text=True, timeout=300)
    found = {what: int(rate) for what, rate in re.findall(r'virtax-try: (.*?): \d+ faults in .*?, (\d+) faults/s', said.stdout + said.stderr)}
    assert said.returncode == 0 and len(found) > 10, (said.stdout + said.stderr)[-1000:]
    return found


def main():
    folder, test = sys.argv[1:]
    stock = subprocess.run(['modinfo', '-n', 'virtax_host'], capture_output=True, text=True, check=True).stdout.strip()
    ours = f'{folder}/host/virtax_host.ko'
    rates = {name: collections.defaultdict(list) for name in ('virtax', 'shell', 'looked at')}
    for _ in range(ROUNDS):      # in turn, so that a server that slows down slows all three
        for name, found in rates.items():
            module(stock if name == 'virtax' else ours)
            if name == 'looked at':
                with open(CHECK, 'w') as file:
                    file.write('Y')
            for what, rate in measured(test).items():
                found[what].append(rate)
    print(f'{"faults a second, the median of " + str(ROUNDS):52}{"virtax":>10}{"shell":>10}{"looked at":>10}')
    middle = {name: {what: statistics.median(each) for what, each in found.items()} for name, found in rates.items()}
    for what in middle['virtax']:
        print(f'{what:52}' + ''.join(f'{middle[name][what]:10.0f}' for name in rates))
    share = {name: math.exp(statistics.mean(math.log(middle[name][what] / middle['virtax'][what]) for what in middle['virtax'])) for name in rates}
    good = share['shell'] >= LEAST
    print(f'{"ok  " if good else "FAIL"} the shell answers faults at {share["shell"]:.1%} of the speed of virtax\'s own module, {LEAST:.0%} or more; with every page looked at {share["looked at"]:.1%}')
    return not good


if __name__ == '__main__':
    sys.exit(main())
