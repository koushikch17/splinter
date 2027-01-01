#!/usr/bin/env python3
"""Breaks a machine in one way, lets `splinter find` look for the cure, and heals the running machine with it.

usage: sudo -E env PATH=$PATH python3 faults/try_fault.py FAULT [--parallel 4] [--cpus 2] [--out result.json]
       python3 faults/try_fault.py --plant-only     only checks that every fault makes the machine sick"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

from fault_machine import FAULTS, health, make, pair
from splinter_mix import Copy, Failed, end, vx

HERE = os.path.dirname(os.path.abspath(__file__))
SPLINTER = os.path.join(HERE, '..', 'splinter')
CHECK = os.path.join(HERE, 'health_redis.py')


def one(fault, parallel, cpus=1):
    """What came of it. Nothing is hidden: a fault that is not solved says so."""
    started, machine, points = time.monotonic(), make(f'fault-{os.getpid()}', cpus), []
    result = {'fault': fault, 'verdict': 'not-found', 'healed': False}
    try:
        points += pair(machine, fault, f'fault-{os.getpid()}')
        with tempfile.TemporaryDirectory() as folder:
            paper = f'{folder}/certificate.json'
            subprocess.run([sys.executable, SPLINTER, 'find', *points, '--health', CHECK, '--case', fault, '--out', paper,
                            '--parallel', str(parallel), '--limit', '8', '--most', '2000'])
            if os.path.exists(paper):
                with open(paper) as file:
                    result.update(json.load(file))
            if result['verdict'] == 'found':
                subprocess.run([sys.executable, SPLINTER, 'heal', machine, '--certificate', paper, '--health', CHECK, '--undo', f'{folder}/undo.json'])
                result['healed'] = health(machine)[0] == 'healthy'
    finally:
        end(machine)
        for point in points:
            vx('point', 'remove', point)
    result['seconds'] = round(time.monotonic() - started)
    return result


def plant(fault):
    """Only breaks a machine, and looks whether two copies of each point are what they should be."""
    name = f'fault-{fault}'
    machine, points = make(name), []
    try:
        points += pair(machine, fault, name)
        seen = []
        for point in points * 2:
            with Copy(point, name) as copy:
                seen.append(health(copy.id, 8)[0])
        good = seen == ['healthy', 'sick'] * 2
        print('ok  ' if good else 'FAIL', fault, '' if good else seen, flush=True)
        return good
    except Failed as failed:
        print('FAIL', failed, flush=True)
        return False
    finally:
        end(machine)
        for point in points:
            vx('point', 'remove', point)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('fault', nargs='?', choices=list(FAULTS))
    parser.add_argument('--parallel', type=int, default=4)
    parser.add_argument('--cpus', type=int, default=1, help='processors of the machine')
    parser.add_argument('--out')
    parser.add_argument('--plant-only', action='store_true')
    options = parser.parse_args()
    if options.plant_only:
        with ThreadPoolExecutor(options.parallel) as pool:
            return list(pool.map(plant, FAULTS)).count(False)
    if not options.fault:
        parser.error('which fault?')
    result = one(options.fault, options.parallel, options.cpus)
    print(json.dumps(result))
    if options.out:
        with open(options.out, 'w') as file:
            json.dump(result, file)
    return 0      # a fault that is not solved is a result, not an error


if __name__ == '__main__':
    sys.exit(main())
