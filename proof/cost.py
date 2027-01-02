#!/usr/bin/env python3
"""What the takeover costs: virtax's own measure of memory faults, before it, with our code in each way, and after it is given back.

usage: sudo python3 proof/cost.py FOLDER TEST [--rounds 5]     TEST is virtax's built test program. cost.sh calls this.
No machine may run. virtax's module stays loaded all the time, so it is the very same one in every column."""
import argparse
import collections
import math
import os
import statistics
import sys

import attached
import swap
from cost_measure import measured

LEAST = 0.8      # of the speed of virtax's own module, over all measures
WAYS = ('stock', 'through us', 'ours', 'repair on', 'looked at', 'given back')


def main():
    options = argparse.ArgumentParser(usage=__doc__.split('usage: ')[1])
    options.add_argument('folder')
    options.add_argument('test')
    options.add_argument('--rounds', type=int, default=5)
    options = options.parse_args()
    folder, rates = os.path.abspath(options.folder), {way: collections.defaultdict(list) for way in WAYS}

    def look(way):
        for what, rate in measured(options.test).items():
            rates[way][what].append(rate)
    for _ in range(options.rounds):      # in turn, so that a server that slows down slows all
        look('stock')
        attached.on(folder, repair=False)
        look('ours')
        attached.to(attached.STOCK)      # virtax's own code, but every call goes through our shell
        look('through us')
        attached.to(attached.BUILT_IN)
        swap.write('arm', 1)
        look('repair on')
        swap.write('check_always', 'Y')
        look('looked at')
        swap.write('check_always', 'N')
        attached.off()
        look('given back')
    middle = {way: {what: statistics.median(each) for what, each in found.items()} for way, found in rates.items()}
    print(f'{"faults a second, the median of " + str(options.rounds):52}' + ''.join(f'{way:>12}' for way in WAYS))
    for what in middle['stock']:
        print(f'{what:52}' + ''.join(f'{middle[way][what]:12.0f}' for way in WAYS))
    share = {way: math.exp(statistics.mean(math.log(middle[way][what] / middle['stock'][what]) for what in middle['stock'])) for way in WAYS}
    print(f'{"of the speed of virtax alone":52}' + ''.join(f'{share[way]:12.1%}' for way in WAYS))
    good = share['repair on'] >= LEAST
    print('ok  ' if good else 'FAIL', f'with the repair on it is {LEAST:.0%} or more')
    return not good


if __name__ == '__main__':
    sys.exit(main())
