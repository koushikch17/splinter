#!/usr/bin/env python3
"""Adds up what the servers of the proof found.

usage: proof/sum.py SERVERS ENVOY-FOLDER FAULT-FOLDER     A server that gave no result counts as not good."""
import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'faults'))
from fault_machine import FAULTS


def read(folder):
    found = []
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        with open(os.path.join(folder, name)) as file:
            found.append(json.load(file))
    return found


servers, results, faults = int(sys.argv[1]), read(sys.argv[2]), {one['fault']: one for one in read(sys.argv[3])}
whole = [one for one in results if 'heals' in one]
others, held = Counter(), []
for one in whole:
    others.update(one['other_words'])
    held += one['heals']['held_ms']
held.sort()
print(f'## Envoy issue 50320 on {servers} new servers\n\n| | |\n|---|---|')
print(f'| Every check good | {sum(not one["failed"] for one in results)} of {servers} |')
print(f'| The search found one word | {sum(len(one.get("found", [])) == 1 for one in results)} of {servers} |')
print(f'| Values found, sick and healthy | {dict(Counter((word["sick"], word["healthy"]) for one in results for word in one.get("found", [])))} |')
if whole:
    print(f'| Words that differed | {min(one["words"] for one in whole)} to {max(one["words"] for one in whole)} |')
    print(f'| Other words, each alone in a sick machine | cured {others["healthy"]} of {sum(others.values())} {dict(others)} |')
    print(f'| Live heals | {sum(one["heals"]["good"] for one in whole)} of {sum(one["heals"]["times"] for one in whole)} |')
    print(f'| Answers on the connection that stayed open | {sum(one["heals"]["client_answers"] for one in whole)} |')
    print(f'| The running machine was held | {held[len(held) // 2]:.1f} ms at the median, {held[-1]:.1f} ms at most |')
    print(f'| Time of a whole test | {min(one["seconds"] for one in whole)} to {max(one["seconds"] for one in whole)} s |')
for one in results:
    for what in one['failed']:
        print(f'\nFailed: {what}')

solved = [name for name in FAULTS if faults.get(name, {}).get('healed')]
print(f'\n## {len(FAULTS)} planted faults: the search found a cure that holds, and healed the running machine, in {len(solved)}\n')
print('| Fault | Result | Words | Machines tried | Cures | Breaks a healthy one | Other words cure | Seconds |\n|---|---|---|---|---|---|---|---|')
for name in FAULTS:
    one = faults.get(name)
    if not one or 'trials' not in one:
        print(f'| {name} | no result | | | | | | |')
        continue
    result = 'healed' if one['healed'] else one['verdict'] + ', not healed'
    proof = [f'{good} of {of}' if of else '' for good, of in (one['proof'][kind] for kind in ('cure', 'reverse', 'random'))]
    print(f'| {name} | {result} | {len(one["words"]) or ""} | {one["trials"]} | {" | ".join(proof)} | {one["seconds"]} |')
