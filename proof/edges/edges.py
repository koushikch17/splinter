#!/usr/bin/env python3
"""The part of edges.sh that needs virtax: proof/run.sh proof/edges.py make | there | away | watch. Our code is right here: no fault is planted."""
import os
import signal
import subprocess
import sys
import time

import attached      # first: it sets where modules are looked for
from common import kernel_says, make, trouble
from crowd import Busy, Crowd
from splinter_mix import end, vx, waited

NAME = 'of-my-own'
NOTE = '/run/virtax_attach.watch'


def line(good, what, more=''):
    print('ok     ' if good else 'BROKEN ', what, more, flush=True)


def told(text):
    print(*(f'        | {each}' for each in text.splitlines()), sep='\n', flush=True)


def module(name):
    try:
        with open(f'{attached.PLACE}/{name}') as file:
            return file.read().strip()
    except OSError:
        return ''


def noted():
    try:
        with open(NOTE) as file:
            return file.read().strip()
    except OSError:
        return ''


def ask(*words):
    ran = subprocess.run([sys.executable, attached.TOOL, *words], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=300)
    print(f'        attach.py {" ".join(words)} ended with {ran.returncode}')
    told(ran.stdout)
    return ran.returncode, ran.stdout


class Watching:
    """attach.py on --watch, started as the text of attach.py says: with nohup."""
    def __init__(self, minutes=1):
        self.log = open('/root/edges-watch.log', 'w+')
        self.began = time.monotonic()
        self.tool = subprocess.Popen(['nohup', sys.executable, '-u', attached.TOOL, 'on', '--watch', str(minutes)], stdin=subprocess.DEVNULL,
                                     stdout=self.log, stderr=subprocess.STDOUT)
        self.on = waited(lambda: noted().startswith('since') and module('state') == 'trial' or self.tool.poll() is not None, 180) and self.tool.poll() is None
        if not self.on:
            line(False, 'the watch begins')
            self.said()

    def said(self):
        self.log.seek(0)
        text = self.log.read()
        told(text)
        return text


def commands(crowd):
    """A second attach and a detach during a watch, and then the hang-up of the connection."""
    print('\n-- a second attach, a detach and status during the watch')
    one = Watching()
    if not one.on:
        return
    was = noted()
    again, off, seen = ask('on', '--watch', '1')[0], ask('off')[0], ask('status')[1]
    line((again, off) == (3, 3), 'a second attach and a detach are refused', (again, off))
    line(one.tool.poll() is None and module('state') == 'trial' and noted() == was, 'and the watch goes on as it was')
    line('since' in seen and 'compared' in seen, 'status tells of the watch')
    print('-- the connection breaks: SIGHUP to attach.py, which was started with nohup')
    time.sleep(2)
    one.tool.send_signal(signal.SIGHUP)
    time.sleep(12)
    on = one.tool.poll() is None and module('state') == 'trial'
    line(on, 'with nohup the watch outlives the connection, as attach.py says', '' if on else f'IT ENDED with {one.tool.poll()}; module: {module("brain") or "taken out"}; note: {noted()}')
    if one.tool.poll() is None:
        one.tool.send_signal(signal.SIGINT)
        one.tool.wait(120)
    one.said()
    ask('off')


def killed(crowd):
    """kill -9 with right code: nobody confirms it, so the module must go back when the time is over."""
    print('\n-- kill -9 during the watch of right code, and nobody does anything')
    one, said = Watching(), len(kernel_says())
    if not one.on:
        return
    one.tool.kill()
    one.tool.wait()
    line((module('brain'), module('state')) == ('built-in', 'trial'), 'attach.py is gone, our code answers, still on trial')
    back = waited(lambda: module('brain') == 'stock' and module('state') == 'idle', 180)
    took = time.monotonic() - one.began
    line(bool(back) and 100 < took < 150, "virtax's own code is back by itself after the minute and 60 s more", f'{took:.0f} s after attach began, the module says: {module("last")}')
    told('\n'.join(each for each in kernel_says()[said:] if 'virtax_host: ' in each))
    code, seen = ask('status')
    line(code == 1 and 'expired' in seen, 'status says so')
    code, _ = ask('on')
    line(code == 0 and module('arm') == 'Y', 'attach goes on from there, and the repair is on')


def half_way(crowd):
    """Ours was kept and the repair is off: so it is when a detach could not end ("Ours goes on answering, without the repair"). Made by hand here."""
    print('\n-- attach --watch when our code was kept before and the repair is off')
    if ask('on')[0]:                # the part before took it out
        line(False, 'attach before this part')
        return
    with open(f'{attached.PLACE}/arm', 'w') as file:
        file.write('0')
    began = time.monotonic()
    code, said = ask('on', '--watch', '1')
    took = time.monotonic() - began
    line(took > 50 or 'nothing is watched' in said or code, '--watch watches, or says that it does not', f'it ended with {code} after {took:.0f} s')
    ask('off')


def killed_then_off(crowd):
    print('\n-- kill -9 during the watch, then detach')
    one = Watching()
    if not one.on:
        return
    one.tool.kill()
    one.tool.wait()
    code, _ = ask('off')
    line(code == 0 and not attached.loaded() and not noted(), 'detach takes it out at once, and the note of the watch is gone')


def loaded(crowd):
    """More programs than processors, and copies that start and end. Right code that is refused here is a refusal, not harm."""
    print('\n-- a watch of one minute while every processor is busy twice')
    burn = [subprocess.Popen(['sh', '-c', 'while :; do :; done']) for _ in range(2 * os.cpu_count())]
    busy = Busy(crowd)
    try:
        code, said = ask('on', '--watch', '1')
    finally:
        ended = busy.ended()
        for each in burn:
            each.kill()
            each.wait()
    if code:
        print(f'note    right code was not kept under load, attach ended with {code}')
        line(code == 3 and not attached.loaded(), 'and then all was taken back')
    else:
        line('none was wrong' in said and module('arm') == 'Y', 'right code is kept under load, and the repair is on')
    line(ended and not busy.bad, 'the copies were right', busy.bad[:3])
    if attached.loaded():
        ask('off')


def watch():
    said, crowd = len(kernel_says()), Crowd('edges')
    try:
        attached.build()
        for part in (commands, killed, half_way, killed_then_off, loaded):
            part(crowd)
            if attached.loaded():
                ask('off', '--lost')
            bad = crowd.wrong()
            line(not bad, f'after "{part.__name__}" no machine noticed', bad[:3])
    finally:
        if attached.loaded():
            ask('off', '--lost')
        crowd.end()
        if os.path.exists('/root/edges-watch.log'):
            os.remove('/root/edges-watch.log')
    bad = trouble(kernel_says()[said:])
    line(not bad, 'Linux reports no trouble', bad[:3])
    print('edges: came to its end')


def main():
    if sys.argv[1] == 'make':
        print('a machine of my own:', make(NAME))
    elif sys.argv[1] == 'there':
        return 0 if any(each['name'] == NAME for each in vx('machine', 'list')['machines']) else 1
    elif sys.argv[1] == 'away':
        for each in vx('machine', 'list')['machines']:
            if each['name'] == NAME:
                end(each['id'])
    else:
        watch()


if __name__ == '__main__':
    sys.exit(main())
