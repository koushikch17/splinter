#!/usr/bin/env python3
"""Swaps the code that answers a machine's memory faults 100 times, while machines run and keep faulting.

usage: sudo python3 module/first/test_swap.py FOLDER [--swaps 100]     (after build.sh and load.sh)"""
import argparse
import itertools
import os
import statistics
import subprocess
import sys
import threading
import time

from common import check, counted, failures, inside, kernel_says, make, monitors, trouble, whole
from splinter_mix import Copy, Failed, capture, end, start_id, vx


def parameter(module, name):
    with open(f'/sys/module/{module}/parameters/{name}') as file:
        return int(file.read())


def main():
    options = argparse.ArgumentParser()
    options.add_argument('folder')
    options.add_argument('--swaps', type=int, default=100)
    options = options.parse_args()
    said, machine, points = len(kernel_says()), make('swap-test'), []
    stop, copies, captures, wrong = threading.Event(), [], [], []
    try:
        began, before, first = start_id(machine), set(monitors()), counted(machine)
        points.append(capture(machine, 'swap-start'))
        refused = subprocess.run(['rmmod', 'virtax_host'], capture_output=True, text=True)
        check('the whole module cannot be taken out while a machine runs', refused.returncode != 0, refused.stderr.strip())

        def start_copies():      # new machines fault on all they touch
            for number in itertools.count():
                if stop.is_set():
                    return
                try:
                    with Copy(points[0], f'swap-copy-{number}') as copy:
                        copies.append(copy.running and whole(copy.id))
                except Failed as failed:
                    wrong.append(str(failed))

        def take_points():      # after each, every page the machine writes faults again
            while not stop.is_set():
                try:
                    vx('point', 'remove', capture(machine, 'swap-during'))
                    captures.append(1)
                except Failed as failed:
                    wrong.append(str(failed))

        threads = [threading.Thread(target=work) for work in (start_copies, take_points)]
        for thread in threads:
            thread.start()
        served, waits, parts = [], [], itertools.cycle(('virtax_part_a', 'virtax_part_b'))
        last = None
        for _ in range(options.swaps):
            part = next(parts)
            subprocess.run(['insmod', f'{options.folder}/part/{part}.ko'], check=True)
            waits.append(parameter('virtax_host', 'swap_ns') / 1000)
            if last:
                served.append(parameter(last, 'served'))
                subprocess.run(['rmmod', last], check=True)
            last = part
            time.sleep(0.3)
        served.append(parameter(last, 'served'))
        stop.set()
        for thread in threads:
            thread.join()

        check(f'{options.swaps} swaps', parameter('virtax_host', 'swaps') == options.swaps)
        check('every part answered faults before the next one came', min(served) > 0, f'{min(served)} at the least, {sum(served)} in all')
        check('only the last part is still loaded', [name for name in os.listdir('/sys/module') if name.startswith('virtax_part')] == [last], last)
        after = counted(machine)
        check('the machine went on, and no check of its memory was wrong', bool(after) and after[0] > first[0] and after[1] == 0, f'{first} -> {after}')
        check('its first 16 MiB are what they were', whole(machine))
        check('it is the same machine in the same process', start_id(machine) == began and before <= set(monitors()))
        check('every copy started meanwhile had its memory right', len(copies) > 0 and all(copies), f'{sum(copies)} of {len(copies)}')
        check('points were taken meanwhile', len(captures) > 0 and not wrong, f'{len(captures)} {wrong[:2]}')
        bad = trouble(kernel_says()[said:])
        check('Linux reports no trouble', not bad, bad[:3])
        print(f'     a swap waited {statistics.median(waits):.0f} us for the old code at the median, {max(waits):.0f} us at most')
    finally:
        stop.set()
        end(machine)
        for point in points:
            vx('point', 'remove', point)
    print(f'{len(failures)} failed: {failures}' if failures else 'all good')
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
