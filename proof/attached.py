"""The attach module as the tests in proof/ see it. Every file of it that they read or write is named here and nowhere else.

It goes in and out through module/attach/attach.py, as on anybody's server. The tests turn its switches themselves only for what that tool never does."""
import errno
import importlib.util
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[1:1] = [os.path.join(ROOT, 'module', 'live'), os.path.join(ROOT, 'module', 'first'), os.path.join(ROOT, 'mixed')]
import swap  # noqa: E402

NAME = 'virtax_attach'
PLACE = f'/sys/module/{NAME}/parameters'
PATCH = f'/sys/kernel/livepatch/{NAME}'
TOOL = os.path.join(ROOT, 'module', 'attach', 'attach.py')
STOCK = 'stock'
BUILT_IN = 'built-in'
swap.PLACE = PLACE      # so that swap.py and the tests that use it work on the attach module


def symbols(folder):
    """What code for it is linked against, once it is built there."""
    return f'{folder}/host/Module.symvers'


class Refused(Exception):
    """The module did not take an order, or did not load. `code` is what attach.py ended with, when it was asked."""
    def __init__(self, why, code=None):
        super().__init__(why)
        self.code = code


def number(name):
    return int(swap.read(name))


def account():
    """What became of every failure since the module was loaded, all at one moment: {end: how many}, and `failed` for all."""
    return {name: int(count) for name, count in (each.split('=') for each in swap.read('account').split())}


def failed_before():
    """Pages in all layers that are marked as failed now."""
    return int(swap.read('failed_before').split()[0])


def loaded(name=NAME):
    return os.path.exists(f'/sys/module/{name}')


def insmod(file):
    ran = subprocess.run(['insmod', file], capture_output=True, text=True)
    if ran.returncode:
        raise Refused(ran.stderr.strip())


def patched(wait=120):
    """Waits until every task of Linux has changed over, or the patch is gone."""
    began = time.monotonic()
    while True:
        try:
            with open(f'{PATCH}/transition') as file:
                if file.read().strip() == '0':
                    break
        except OSError:
            break
        if time.monotonic() - began > wait:
            raise swap.Stuck(f'Linux has not changed every task over after {wait} s')
        time.sleep(0.02)


def to(brain, trial=0, wait=60):
    """Swaps. `done`, or how else it ended; with a trial `trial`, unless it is over already."""
    swap.write('trial_ms', trial)
    try:
        return swap.to(brain, wait)
    finally:
        swap.write('trial_ms', 0)


def confirm(wait=10):
    """Keeps the code on trial. The module says EAGAIN while a call has been in it for more than a second, and is then asked again, as attach.py does."""
    until = time.monotonic() + wait
    while True:
        try:
            return swap.confirm()
        except OSError as error:
            if error.errno != errno.EAGAIN or time.monotonic() > until:
                raise
            time.sleep(0.05)


def spares(wait=60):
    """Waits until the layers that machines use have their spares. Whether they have."""
    looks, until = number('looks'), time.monotonic() + wait
    while time.monotonic() < until:
        if number('looks') > looks + 1 and number('waiting') == 0 and number('layers') > 0:
            return True
        time.sleep(0.1)
    return False


def arm(on):
    """The repair on or off, without attach.py. On: waits for the spares too."""
    swap.write('arm', int(on))
    return spares() if on else True


def tool(*words, **environment):
    """Runs attach.py, and prints what it says. The seconds it took."""
    began = time.monotonic()
    ran = subprocess.run([sys.executable, TOOL, *words], capture_output=True, text=True, env={**os.environ, **environment})
    took = time.monotonic() - began
    said = (ran.stdout + ran.stderr).rstrip()
    print(f'     attach.py {" ".join(words)}: {took:.1f} s, ended with {ran.returncode}', *said.splitlines(), sep='\n       | ', flush=True)
    if ran.returncode:
        raise Refused(said, ran.returncode)
    return took


def build():
    """Lets attach.py build its module, as it does once on each server, so that no later time holds it."""
    spec = importlib.util.spec_from_file_location('attach_tool', TOOL)
    spec.loader.exec_module(module := importlib.util.module_from_spec(spec))
    return module.built()


def on(repair=True):
    """Takes the running module over. The seconds that took, all of it: the trial of ten seconds and the spares too."""
    build()
    took = tool('on')
    if swap.read('brain') != BUILT_IN or swap.read('arm') != 'Y':
        raise Refused(f'attach.py is content, but the code is {swap.read("brain")} and the repair {swap.read("arm")}')
    if not repair:
        arm(False)
    elif not spares():
        raise Refused(f'layers without spares: {swap.read("waiting")}, with them {swap.read("layers")}')
    return took


def off(*words):
    """Gives it back to virtax's own code. The seconds that took, until our module is out of Linux."""
    took = tool('off', *words)
    if loaded() or os.path.exists(PATCH):
        raise Refused('attach.py is content, but our module is still there')
    return took


def show():
    """All that the module says of itself, for the log of a test."""
    for name in sorted(os.listdir(PLACE)) if loaded() else []:
        try:
            print(name, swap.read(name).replace('\n', '\n    '))
        except OSError:      # one that is only written
            pass


if __name__ == '__main__':
    show()
