"""The attach module as the tests in proof/ see it. Every file of it that they read or write is named here and nowhere else."""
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
STOCK = 'stock'
BUILT_IN = 'built-in'
swap.PLACE = PLACE      # so that swap.py and the tests that use it work on the attach module


def symbols(folder):
    """What code for it is linked against, once it is built there."""
    return f'{folder}/attach/Module.symvers'


class Refused(Exception):
    """The module did not take an order, or did not load."""


def number(name):
    return int(swap.read(name))


def loaded(name=NAME):
    return os.path.exists(f'/sys/module/{name}')


def insmod(file):
    ran = subprocess.run(['insmod', file], capture_output=True, text=True)
    if ran.returncode:
        raise Refused(ran.stderr.strip())


def patched(wait=120):
    """Waits until every task of Linux has changed over, or the patch is gone. The seconds it took."""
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
    return time.monotonic() - began


def to(brain, trial=0, wait=60):
    """Swaps. `done`, or how else it ended; with a trial `trial`, unless it is over already."""
    swap.write('trial_ms', trial)
    try:
        return swap.to(brain, wait)
    finally:
        swap.write('trial_ms', 0)


def arm(on, wait=60):
    """The repair on or off. On: waits until the layers that machines use have their spares."""
    swap.write('arm', int(on))
    if not on:
        return True
    looks, until = number('looks'), time.monotonic() + wait
    while time.monotonic() < until:
        if number('looks') > looks + 1 and number('waiting') == 0 and number('layers') > 0:
            return True
        time.sleep(0.1)
    return False


def on(folder, repair=True):
    """Takes the running module over. The seconds until every task had changed over."""
    began = time.monotonic()
    insmod(f'{folder}/attach/{NAME}.ko')
    patched()
    took = time.monotonic() - began
    if (said := to(BUILT_IN)) != 'done':
        raise Refused(f'our code does not answer: {said}')
    if repair and not arm(True):
        raise Refused(f'layers without spares: {swap.read("waiting")}, with them {swap.read("layers")}')
    return took


def off():
    """Gives it back to virtax's own code. The seconds from the order until our module is out of Linux."""
    if swap.read('arm') == 'Y':
        arm(False)
    if swap.read('brain') != STOCK and (said := to(STOCK)) != 'done':
        raise Refused(f"virtax's own code does not answer: {said}")
    for name in [name for name in os.listdir('/sys/module') if name.startswith('virtax_brain_')]:
        if said := swap.unload(name):
            raise Refused(said)
    began = time.monotonic()
    with open(f'{PATCH}/enabled', 'w') as file:
        file.write('0')
    patched()
    if said := swap.unload(NAME):
        raise Refused(said)
    return time.monotonic() - began


def show():
    """All that the module says of itself, for the log of a test."""
    for name in sorted(os.listdir(PLACE)) if loaded() else []:
        try:
            print(name, swap.read(name).replace('\n', '\n    '))
        except OSError:      # one that is only written
            pass


if __name__ == '__main__':
    show()
