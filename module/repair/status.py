#!/usr/bin/env python3
"""Says which memory of the running machines is protected, and what was repaired.

usage: sudo python3 module/repair/status.py [--json]     (after build.sh and load.sh)"""
import json
import os
import sys

FOLDER = '/sys/module/virtax_host/parameters'
NUMBERS = ('hooked', 'layers', 'data_pages', 'spare_pages', 'waiting', 'mended', 'spares_mended', 'pages_lost', 'mend_ns')
PAGE = 4096


def status():
    """What the module says of itself. None when it is not loaded."""
    if not os.path.exists(f'{FOLDER}/protect'):
        return None
    now = {}
    for name in ('protect', *NUMBERS):
        with open(f'{FOLDER}/{name}') as file:
            said = file.read().strip()
        now[name] = said == 'Y' if name == 'protect' else int(said)
    return now


def verdict(now):
    if not now['hooked']:
        return 'NOT WORKING: the module does not hear of failures'
    if not now['protect']:
        return 'OFF: a failed page is lost'
    if now['waiting']:
        return f'ON, but {now["waiting"]} of the shared layers have no spares: just made, or over the limit'
    return 'ON: every shared layer has its spares' if now['layers'] else 'ON, and no machines share memory now'


def lines(now):
    data, spare = now['data_pages'] * PAGE / (1 << 20), now['spare_pages'] * PAGE / (1 << 20)
    yield f'Protection        {verdict(now)}'
    yield f'Shared memory     {data:.0f} MiB protected, in {now["layers"]} layer{"s" * (now["layers"] != 1)}'
    yield f'Cost              {spare:.1f} MiB of spares' + (f', {spare / data:.1%} more' if data else '')
    yield f'Repaired          {now["mended"]} pages and {now["spares_mended"]} spares since the module was loaded'
    yield f'Could not repair  {now["pages_lost"]} pages'
    if now['mended']:
        yield f'Last repair       {now["mend_ns"] / 1000:.0f} microseconds'


def main():
    if os.geteuid():
        sys.exit('status: run it with sudo')
    now = status()
    if now is None:
        sys.exit('status: the module with the repair is not loaded. Run build.sh and load.sh first')
    print(json.dumps(now) if '--json' in sys.argv[1:] else '\n'.join(lines(now)))


if __name__ == '__main__':
    main()
