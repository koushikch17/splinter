#!/usr/bin/env python3
"""Sums up the cuts in judge/cut/results, and fails when one of them is not as it should be. Needs no server.

usage: python3 judge/cut/sum.py [FOLDER]

As it should be: the memory is all old or all new, the machine runs with everything it had, the same heal asked again
is done, and nothing is left but the undo file. With the monitor killed its machine is gone: that is counted apart."""
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def whole(seen):
    """Whether the machine still has all it had."""
    return (seen['phase'] == 'running' and seen['old_connection'] == '+PONG' and seen['later_values'] == 20 and seen['same_programs'] and seen['same_start']
            and seen['watcher_goes_on'] and seen['watcher']['mixed'] == 0 and seen['seen_inside'] == seen['memory'])


def main():
    folder, wrong = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'results'), []
    print('| Killed | Steps | Reached | Memory all old | All new | Mixed | Machine has all it had | Asked again: done | Something left |')
    print('|---|---|---|---|---|---|---|---|---|')
    for path in sorted(glob.glob(f'{folder}/order-*.json') + glob.glob(f'{folder}/chain-*.json')):
        with open(path) as file:
            given = json.load(file)
        cases = [one for one in given['cases'] if one.get('call') != 0]
        seen = [one for one in cases if one['reached']]
        name = f'{given["what"]}: {given["victim"]}'
        wrong += [f'{name}: {one["step"]}: not reached' for one in cases if not one['reached']]
        if given['victim'] == 'monitor':
            gone = sum(one['after']['memory'] == 'gone' for one in seen)
            print(f'| {name} | {len(cases)} | {len(seen)} | the machine ended with its monitor in {gone} of {len(seen)} | | | | | {sum(bool(rest(one, "left")) for one in seen)} |')
            continue
        old, new = (sum(one['after']['memory'] == what for one in seen) for what in ('old', 'new'))
        had = sum(whole(one['after']) for one in seen)
        again = sum(not one['again'].get('never') and one['in_the_end']['memory'] == 'new' and one['in_the_end']['health'] == 'healthy' and whole(one['in_the_end']) for one in seen)
        left = sum(bool(rest(one, 'left_in_the_end')) for one in seen)
        print(f'| {name} | {len(cases)} | {len(seen)} | {old} | {new} | {len(seen) - old - new} | {had} | {again} | {left} |')
        for what, number in (('a memory that is mixed', old + new), ('a machine that lost something', had), ('a heal that could not be asked again', again), ('something left behind', len(seen) - left)):
            if number != len(seen):
                wrong.append(f'{name}: {what}, {len(seen) - number} times')
    for line in wrong:
        print('WRONG', line)
    return bool(wrong)


def rest(one, when):
    return {what: many for what, many in one[when].items() if what != 'undo file'}


if __name__ == '__main__':
    sys.exit(main())
