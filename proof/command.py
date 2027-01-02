#!/usr/bin/env python3
"""The command itself: `splinter attach --watch 1`, `status` and `detach`, under five machines that compare their memory.

usage: proof/run.sh proof/command.py     (on a server with virtax as it is released: module/attach/stock.sh)

Our code is right here, so the watch must compare pages, find none wrong and keep it. What the watch does to bad code is in proof/watch.py."""
import os
import re
import subprocess
import sys

import attached      # first: it sets where modules are looked for
from common import check, failures, kernel_says, trouble
from crowd import Crowd

SPLINTER = os.path.join(attached.ROOT, 'splinter')


def splinter(*words):
    """How it ended, and what it said."""
    ran = subprocess.run([sys.executable, SPLINTER, *words], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=600)
    print(f'     splinter {" ".join(words)} ended with {ran.returncode}', *ran.stdout.splitlines(), sep='\n       | ', flush=True)
    return ran.returncode, ran.stdout


def main():
    said, crowd = len(kernel_says()), Crowd('command')
    try:
        code, text = splinter('attach', '--watch', '1')
        check('attach --watch 1 ends well and has watched', code == 0 and re.search(r'^watching .*1 minute more', text, re.M))
        pages = re.search(r'([0-9]+) pages compared, none was wrong', text)
        check('pages were compared, and none was wrong', pages and int(pages[1]) > 0, pages and pages[1])
        code, text = splinter('status')
        check('status: attached, the repair is on, and how the watch ended', code == 0 and re.search(r'^watch .*ended .*1 minute, [0-9]+ pages compared, none was wrong', text, re.M))
        code, _ = splinter('detach')
        check('detach ends well, and our module is out', code == 0 and not attached.loaded())
        code, text = splinter('status')
        check('status says that nothing is attached, and nothing of the watch', code == 1 and not re.search(r'^watch', text, re.M))
        bad = crowd.wrong()
        check('no machine noticed', not bad, bad)
    finally:
        if attached.loaded():
            splinter('detach')
        crowd.end()
    bad = trouble(kernel_says()[said:])
    check('Linux reports no trouble', not bad, bad[:5])
    print(f'command: {len(failures)} failed: {failures}' if failures else 'command: all good')
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
