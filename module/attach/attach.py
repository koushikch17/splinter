#!/usr/bin/env python3
"""Takes over the virtax_host that runs on this server, with the machines on it, and gives it back.

usage: sudo attach.py on [--wait SECONDS]    takes over: memory is repaired and the module's code can be replaced
       sudo attach.py off [--wait SECONDS] [--lost]      gives it back to virtax's own code
       attach.py status                      how things are

`on` may be asked again at any time: it goes on from where things stand. Ctrl-C while it waits takes everything back."""
import argparse
import errno
import fcntl
import glob
import hashlib
import os
import subprocess
import sys
import time
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
NAME = 'virtax_attach'
PLACE = f'/sys/module/{NAME}'
PATCH = f'/sys/kernel/livepatch/{NAME}'
HOST = '/sys/module/virtax_host'
LOCK = '/run/virtax_attach.lock'
KEPT = os.environ.get('VIRTAX_ATTACH_BUILDS', '/var/lib/virtax-attach')       # what was built here, by kernel and build ID
TRIAL = 10                        # seconds that our code answers and every page is compared
SPARES = 60                       # seconds to wait for the spares of the memory that is there already
LEAVE = 60                        # seconds that virtax's own code gets to let go of its calls: it does not hear that it should
SELF_UNDO = 60                    # seconds after which the module itself goes back, when nobody keeps the code


class Refused(Exception):
    """Nothing was changed, or all was taken back."""


def text(path, otherwise=''):
    try:
        with open(path, errors='replace') as file:
            return file.read().strip()
    except OSError:
        return otherwise


def read(name):
    return text(f'{PLACE}/parameters/{name}')


def failed_before():
    """Pages of the machines' memory that are marked as failed now. The module looks at all of them."""
    return int((read('failed_before') or '0').split()[0])


def write(name, value, place=f'{PLACE}/parameters'):
    with open(f'{place}/{name}', 'w') as file:
        file.write(str(value))


def say(what, answer=''):
    print(f'{what:<58} {answer}'.rstrip(), flush=True)


def until(true, seconds):
    end = time.monotonic() + seconds
    while not (found := true()) and time.monotonic() < end:
        time.sleep(0.05)
    return found


# What there is.

def build_id():
    """Of the virtax_host that runs: its ELF note holds three sizes, the name GNU and the ID."""
    with open(f'{HOST}/notes/.note.gnu.build-id', 'rb') as file:
        return file.read()[16:36].hex()


def machines():
    """The monitors that run: {process: when it started}."""
    found = {}
    for stat in glob.glob('/proc/[0-9]*/stat'):
        name, _, rest = text(stat).rpartition(')')
        if name.endswith('(virtax-vmm'):
            found[int(stat.split('/')[2])] = rest.split()[19]
    return found


def stands():
    """In one word: off, loaded (the patch is off, the module still there), over (tasks change over to us), back (they change
    back), gone (virtax's module was replaced under us), or else attached."""
    if not os.path.isdir(PLACE):
        return 'off'
    if read('left') == 'Y':
        return 'gone'
    if not os.path.isdir(PATCH):
        return 'loaded'
    if text(f'{PATCH}/transition') == '1':
        return 'over' if text(f'{PATCH}/enabled') == '1' else 'back'
    return 'attached'


ROOM = 'waits in virtax for room in memory'


def late(all_tasks=False):
    """Which tasks have not changed over, and what each does: {(name, what): how many}. Or which of all tasks wait for room."""
    wanted, found = text(f'{PATCH}/enabled'), Counter()
    for task in glob.glob('/proc/[0-9]*/task/[0-9]*'):
        if not all_tasks and text(f'{task}/patch_state', wanted) in (wanted, '-1'):
            continue
        stack = text(f'{task}/stack')
        what = ROOM if 'virtax_away_wait' in stack else 'is inside virtax' if '[virtax_' in stack else 'runs'
        if what == ROOM or not all_tasks:
            found[text(f'{task}/comm'), what] += 1
    return found


def changed_over(seconds):
    """Waits until every task has changed over. What holds it up is said after five seconds."""
    began, told = time.monotonic(), False
    while stands() in ('over', 'back'):
        past = time.monotonic() - began
        if past > seconds:
            return False
        if past > 5 and not told and (found := late()):
            told = True
            for (name, what), count in found.items():
                print(f'    still waiting for {count} x {name}, which {what}', flush=True)
        time.sleep(0.05)
    return True


# The refusals. All of them come before anything is changed.

def check():
    if not os.path.isdir(HOST):
        raise Refused('virtax_host is not loaded. Start virtax first')
    if os.uname().machine != 'x86_64':
        raise Refused(f'this works on x86-64 only, and this server is {os.uname().machine}')
    if not os.path.isdir('/sys/kernel/livepatch'):
        raise Refused('this Linux was built without livepatch')
    if text('/sys/module/module/parameters/sig_enforce') == 'Y' or '[none]' not in text('/sys/kernel/security/lockdown', '[none]'):
        raise Refused('this Linux only loads signed modules (Secure Boot), and ours is not signed')
    if ' ibt ' in text('/proc/cpuinfo') and 'CONFIG_X86_KERNEL_IBT=y' in text(f'/boot/config-{os.uname().release}'):
        raise Refused('this Linux uses IBT, with which this was never tried')
    if other := [name for name in os.listdir('/sys/kernel/livepatch') if name != NAME]:
        raise Refused(f'another live patch is on ({", ".join(other)}). One that replaces all others would take ours off without a word')


def built():
    """The module for the virtax_host that runs: built here from virtax's source, once. Refuses when that source gives another build."""
    runs = build_id()
    own = hashlib.sha256()
    for path in sorted(path for part in ('live/*.[ch]', 'live/split.py', 'live/build.sh', 'repair/*.[ch]', 'repair/add.py', 'attach/*.[ch]', 'attach/build.sh')
                       for path in glob.glob(f'{HERE}/../{part}')):
        with open(path, 'rb') as file:
            own.update(file.read())
    to = f'{KEPT}/{os.uname().release}-{runs[:16]}-{own.hexdigest()[:12]}'
    if not os.path.exists(f'{to}/{NAME}.ko'):
        ran = subprocess.run(['bash', f'{HERE}/build.sh', to, runs], capture_output=True, text=True)
        if ran.returncode:
            raise Refused((ran.stderr.strip() or ran.stdout.strip() or 'the build failed').splitlines()[-1])
    return f'{to}/{NAME}.ko'


# The steps.

def take_out(seconds):
    if os.path.isdir(PATCH) and text(f'{PATCH}/enabled') == '1':
        write('enabled', 0, PATCH)
    if not changed_over(seconds):
        return False
    until(lambda: not os.path.isdir(PATCH), 30)
    for brain in os.listdir(f'{PLACE}/holders'):
        subprocess.run(['rmmod', brain], capture_output=True)
    ran = None
    def gone():             # Linux lets go of the module a moment after the patch
        nonlocal ran
        ran = subprocess.run(['rmmod', NAME], capture_output=True, text=True)
        return ran.returncode == 0
    if not until(gone, 10):
        raise Refused(f'the patch is off, but the module stays: {ran.stderr.strip()}')
    return True


def settle():
    """Waits until no swap is under way. A trial that somebody left alone ends by itself."""
    if read('state') != 'idle':
        say('a swap of the code is under way. Waiting for its end')
        if read('state') in ('first', 'trial', 'draining'):
            try:
                write('undo', 1)
            except OSError:
                pass
        if not until(lambda: read('state') == 'idle', SELF_UNDO + 30):
            raise Refused(f'the swap of the code does not end ({read("state")})')


def to_stock():
    write('first', 0)
    write('trial_ms', 0)
    if read('arm') == 'Y':
        write('arm', 0)
    settle()
    if read('brain') != 'stock':
        write('limit_ms', LEAVE * 1000)
        write('brain', 'stock')
        if not until(lambda: read('state') == 'idle', LEAVE + 5) or read('brain') != 'stock':
            raise Refused(f'virtax\'s own code is not back: {read("last")}. Our code goes on answering, without the repair')


def on(wait):
    check()
    here = stands()
    before = machines()
    if here == 'back':                  # some tasks have left already. They can come back at once
        write('enabled', 1, PATCH)
        here = 'over'
    if here in ('gone', 'loaded'):
        say('what an earlier attach left', 'is taken out first')
        if not take_out(wait):
            raise Refused('an earlier detach has not ended. Ask again later')
        here = 'off'
    if here == 'attached' and read('arm') == 'Y':
        say('attached already', f'{len(before)} machines; the code is {read("brain")}, the repair is on')
        return
    if here == 'off':
        file = built()
        say('the running virtax_host is the source we know', build_id()[:16])
        ran = subprocess.run(['insmod', file], capture_output=True, text=True)
        if ran.returncode:
            raise Refused(f'Linux did not take our module: {ran.stderr.strip()}. See dmesg')
    try:
        if not changed_over(wait):
            raise Refused(explain(late(), wait))
        say('every call goes through us, virtax\'s own code answers')
        keep_ours()
        arm()
    except (Refused, KeyboardInterrupt, OSError) as error:
        say('taking it back')
        why = str(error) or 'stopped by you'
        try:
            to_stock()
            if not take_out(wait):
                raise Refused(explain(late(), wait))
        except Refused as stuck:
            raise Refused(f'{why}\nIt could not be taken back yet, so virtax\'s own code answers through us: {stuck}\nNo machine is harmed by that. `off` goes on with it')
        raise Refused(why)
    after = machines()
    say('machines', f'{len(before)} before, {len(after)} now, {len(before.items() & after.items())} the same processes')


def keep_ours():
    settle()
    if read('brain') != 'stock':
        return
    if failed := failed_before():
        raise Refused(f'{failed} pages of the machines\' memory failed before. virtax lets machines read them, our code would end them')
    write('first', 0)
    write('trial_ms', SELF_UNDO * 1000)
    write('limit_ms', LEAVE * 1000)
    checked, wrong = int(read('pages_checked')), int(read('pages_wrong'))
    write('brain', 'built-in')
    if not until(lambda: read('state') in ('trial', 'idle'), LEAVE + 5):
        raise Refused(explain(late(all_tasks=True), LEAVE, 'some calls do not leave virtax\'s own code'))
    until(lambda: read('state') != 'trial', TRIAL)
    try:
        write('confirm', 1)
    except OSError:
        until(lambda: read('state') == 'idle', 60)
        raise Refused(f'our code was not kept: {read("last")}, {read("wrong")}')
    write('trial_ms', 0)
    say('trial: our code answers, every page is compared', f'kept. {int(read("pages_checked")) - checked} pages, {int(read("pages_wrong")) - wrong} wrong')


def arm():
    try:
        write('arm', 1)
    except OSError as error:
        raise Refused(f'the repair did not start: {failed_before()} pages failed meanwhile' if error.errno == errno.EHWPOISON else
                      f'the repair did not start: {error.strerror}. See dmesg')
    if read('hooked') != '1':
        raise Refused('the repair does not hear of failures: something else has the hook on memory_failure')
    if not machines():
        say('repair', 'on. No machine runs yet')
    elif until(lambda: read('layers') != '0' and read('waiting') == '0', SPARES):
        say('repair', f'on. {read("layers")} layers, {read("data_pages")} pages are protected')
    else:
        say('repair', f'on, but {read("waiting")} layers have no spares after {SPARES} s. {read("layers")} layers, {read("data_pages")} pages are protected')


def explain(found, wait, what='not every task has changed over'):
    lines = [f'after {wait} s {what}:'] + [f'    {count} x {name}, which {what}' for (name, what), count in found.items()]
    if any(what == ROOM for _, what in found):
        lines.append('Machines wait for memory: the limit for memory is reached and nothing can be put away. Raise the limit, then ask again')
    return '\n'.join(lines)


def off(wait, lost):
    here = stands()
    if here == 'off':
        say('not attached')
        return
    before = machines()
    if here == 'attached':
        if (failed := failed_before()) and read('arm') == 'Y' and not lost:
            raise Refused(f'{failed} failed pages are still in the machines\' memory. We give them to nobody, virtax\'s own code would.\n'
                          'End the machines that had them, or say `off --lost`')
        to_stock()
        say('virtax\'s own code answers, the repair is off')
    if not take_out(wait):
        raise Refused(f'{explain(late(), wait)}\nNothing is harmed: virtax\'s own code answers. `off` again waits on, `on` takes over again')
    after = machines()
    say('given back', f'{len(before)} machines before, {len(after)} now, {len(before.items() & after.items())} the same processes')


def status():
    here = stands()
    print({'off': 'not attached', 'loaded': 'half off: `off` takes the rest out', 'over': 'taking over, not every task has changed yet',
           'back': 'giving back, not every task has changed yet', 'gone': 'virtax loaded another virtax_host, which runs its own code. `off`, then `on`',
           'attached': 'attached'}[here])
    if here in ('over', 'back'):
        for (name, what), count in late().items():
            print(f'    {count} x {name}, which {what}')
    if here in ('attached', 'over'):
        print(f'code     {read("brain")} ({read("state")}), last swap: {read("last")}')
        print('repair   ' + (f'on: {read("layers")} layers, {read("mended")} pages rebuilt, {read("pages_lost")} lost, {read("waiting")} layers wait'
                             if read('arm') == 'Y' else 'off'))
    print(f'machines {len(machines())}')
    return here not in ('attached',)


def main():
    options = argparse.ArgumentParser(usage=__doc__.split('usage: ')[1])
    options.add_argument('what', choices=('on', 'off', 'status'))
    options.add_argument('--wait', type=int, default=60)
    options.add_argument('--lost', action='store_true')
    options = options.parse_args()
    if os.geteuid():
        sys.exit('attach: this needs root')
    if options.what == 'status':
        return status()
    with open(LOCK, 'a+') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            sys.exit('attach: another attach is at work')
        try:
            on(options.wait) if options.what == 'on' else off(options.wait, options.lost)
        except Refused as why:
            sys.exit(f'attach: refused. {why}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
