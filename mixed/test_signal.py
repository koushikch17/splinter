#!/usr/bin/env python3
"""Does a stop reach a program that waits for stdin while its threads start other programs? Needs Linux, no virtax.

usage: test_signal.py [TIMES]

Each time a small program is started that does what the runner does: threads start programs and threads, the main
thread waits for a line that never comes. Then it gets one SIGTERM. It is tried in two ways: `plain` reads stdin as
the runner did before, `pipe` as virtax_runner.py does now. `pipe` has to end every time. How often `plain` does
not end is only printed."""
import os
import signal
import subprocess
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import virtax_runner

THREADS = 12
WAIT = 10       # seconds to end in; it takes a few thousandths


def program(way):
    def work():
        while True:
            subprocess.run(['true'])
            threading.Thread(target=int).start()
    virtax_runner.Asked.quiet = way == 'pipe'
    signal.signal(signal.SIGTERM, virtax_runner.stop)
    for _ in range(THREADS):
        threading.Thread(target=work, daemon=True).start()
    print('ready', flush=True)
    try:
        for _ in sys.stdin.buffer if way == 'plain' else virtax_runner.lines_until_stopped():
            pass
    except virtax_runner.Stopped:
        os._exit(7)         # the threads never end


def one(way, number):
    """Whether it ended, and if not: what Linux says about its main thread."""
    process = subprocess.Popen([sys.executable, __file__, '--program', way], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        process.stdout.readline()
        time.sleep(0.1 + number % 50 / 500)
        process.send_signal(signal.SIGTERM)
        try:
            return 'ended' if process.wait(WAIT) == 7 else f'ended with {process.returncode}', ''
        except subprocess.TimeoutExpired:
            with open(f'/proc/{process.pid}/status') as status, open(f'/proc/{process.pid}/syscall') as call:
                facts = [' '.join(line.split()) for line in status if line.startswith(('State', 'SigPnd', 'ShdPnd', 'SigBlk', 'SigIgn'))]
                return 'did not end', f'main thread: {", ".join(facts)}, system call {" ".join(call.read().split()[:2])}'
    finally:
        process.kill()
        process.communicate()


def main():
    times, bad = int(sys.argv[1]) if len(sys.argv) > 1 else 200, False
    for way in ('plain', 'pipe'):
        begun = time.monotonic()
        with ThreadPoolExecutor(4) as pool:
            ends = list(pool.map(lambda number: one(way, number), range(times)))
        found = Counter(end for end, _ in ends)
        print(f'{way}: {dict(found)} of {times}, in {time.monotonic() - begun:.0f} s', flush=True)
        for _, more in [end for end in ends if end[1]][:3]:
            print('  ', more, flush=True)
        bad = bad or way == 'pipe' and found['ended'] != times
    print('FAIL: a stop was lost' if bad else 'ok: with the pipe every stop arrived')
    return bad


if __name__ == '__main__':
    sys.exit(program(sys.argv[2]) if sys.argv[1:2] == ['--program'] else main())
