#!/usr/bin/env python3
"""Takes the virtax_host that runs over and gives it back, again and again, with attach.py and under real machines.

Five machines compare their memory all the time. Beside them copies start and end, and points are taken, also while the code
changes. In every round shared pages fail and must be rebuilt. Some rounds have more in them, see ROUNDS.
At the end another live patch comes that replaces all others: ours must let go of the memory before, and nobody may notice.

usage: proof/run.sh module/attach/test_attach.py [FOLDER] [--rounds 20]     (after module/attach/stock.sh. FOLDER is not used)"""
import argparse
import os
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[1:1] = [os.path.join(HERE, '..', '..', 'proof')]
import attached  # noqa: E402
import swap  # noqa: E402
from crowd import Busy, Crowd  # noqa: E402
from common import check, failures, kernel_says, monitors, trouble  # noqa: E402
from splinter_mix import Failed, vx, waited  # noqa: E402
from test_catch import fail  # noqa: E402

ATTACH = os.path.join(HERE, 'attach.py')
PAGES = 10
OTHER = '''#include <linux/livepatch.h>
#include <linux/module.h>
#include <linux/seq_file.h>
static int another(struct seq_file *file, void *unused) { seq_puts(file, "another live patch\\n"); return 0; }
static struct klp_func funcs[] = { { .old_name = "cmdline_proc_show", .new_func = another }, { } };
static struct klp_object objects[] = { { .funcs = funcs }, { } };
static struct klp_patch patch = { .mod = THIS_MODULE, .objs = objects, .replace = true };
static int __init start(void) { return klp_enable_patch(&patch); }
static void __exit end(void) { }
module_init(start); module_exit(end);
MODULE_LICENSE("GPL"); MODULE_DESCRIPTION("for a test: a live patch that replaces all others"); MODULE_INFO(livepatch, "Y");
'''


def begin(order):
    """attach.py in the background."""
    return subprocess.Popen([sys.executable, ATTACH, order], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def code(*words):
    """What attach.py ends with, and what it says."""
    ran = subprocess.run([sys.executable, ATTACH, *words], capture_output=True, text=True)
    said = ran.stdout + ran.stderr
    print(f'     attach.py {" ".join(words)}: ended with {ran.returncode}', *said.splitlines(), sep='\n       | ', flush=True)
    return ran.returncode


def parameter(name):
    try:
        return swap.read(name)
    except OSError:
        return ''


def changing(enabled):
    """Whether tasks change over now: with 1 to us, with 0 back."""
    try:
        return all(open(f'{attached.PATCH}/{name}').read().strip() == value for name, value in (('transition', '1'), ('enabled', enabled)))
    except OSError:
        return False


def soon(true, seconds=90):
    """As waited(), but it looks a hundred times as often: some moments are short."""
    until = time.monotonic() + seconds
    while not (found := true()) and time.monotonic() < until:
        time.sleep(0.002)
    return found


def hit(order, when, how):
    """Ends attach.py with a signal at a moment. What it ended with. A moment can be over before we see it: then once more, five times at most."""
    for _ in range(5):
        tool = begin(order)
        came = soon(lambda: when() or tool.poll() is not None) and tool.poll() is None
        if came:
            tool.send_signal(how)
        said, _ = tool.communicate(timeout=300)
        print(f'     attach.py {order}, {how.name}: ended with {tool.returncode}', *said.splitlines(), sep='\n       | ', flush=True)
        if came:
            return tool.returncode
        print('     the moment was too short', flush=True)
        attached.off() if order == 'on' else attached.on()
    return None


# What a round has in it besides on and off. Each leaves the module attached.

def plain(test):
    test.on()


def twice(test):
    test.on()
    swaps = parameter('swaps')
    check('asked twice: nothing more is done', code('on') == 0 and parameter('swaps') == swaps)
    check('status says that it is attached', code('status') == 0)


def two_at_once(test):
    one = begin('on')
    soon(attached.loaded)
    check('a second one at the same time is refused, with 3', code('on') == 3)
    said, _ = one.communicate(timeout=300)
    check('and the first goes on', one.returncode == 0, said)


def killed_in_the_trial(test):
    check('killed in the trial', hit('on', lambda: parameter('state') == 'trial', signal.SIGKILL) == -signal.SIGKILL)
    test.on()


def killed_on_the_way_in(test):
    check('killed while tasks change over to us', hit('on', lambda: changing('1'), signal.SIGKILL) == -signal.SIGKILL)
    check('status does not call that attached', code('status') == 1)
    test.on()


def killed_on_the_way_out(test):
    test.on()
    check('killed while tasks change back', hit('off', lambda: changing('0'), signal.SIGKILL) == -signal.SIGKILL)
    check('status does not call that attached either', code('status') == 1)
    test.on()


def given_up_on_the_way_out(test):
    """And `off` ends what was begun."""
    test.on()
    check('killed while tasks change back, once more', hit('off', lambda: changing('0'), signal.SIGKILL) == -signal.SIGKILL)
    check('off goes on with it', code('off') == 0 and not attached.loaded())
    test.on()


def stopped(test):
    check('Ctrl-C in the trial takes all back, with 3', hit('on', lambda: parameter('state') == 'trial', signal.SIGINT) == 3 and not attached.loaded())
    check('so does a lost connection while tasks change over', hit('on', lambda: changing('1'), signal.SIGHUP) == 3 and not attached.loaded())
    test.on()


def worker(test):
    """virtax's worker starts again under the machines, as in an update of virtax."""
    test.on()
    test.quiet()
    subprocess.run(['systemctl', 'restart', 'virtax-worker'], check=True)
    check('the worker answers again', waited(answers, 60))
    check('and we are attached as before', (parameter('arm'), parameter('brain'), parameter('left'), parameter('whole')) == ('Y', attached.BUILT_IN, 'N', 'Y'))
    test.noisy()


def answers():
    try:
        return vx('machine', 'list') is not None
    except Failed:
        return False


ROUNDS = {3: twice, 5: two_at_once, 7: worker, 9: killed_in_the_trial, 11: killed_on_the_way_in, 13: killed_on_the_way_out, 15: given_up_on_the_way_out, 17: stopped}


class Test:
    def __init__(self):
        self.crowd, self.busy, self.copies, self.points = Crowd(), None, 0, 0
        self.took, self.gave, self.failed, self.rebuilt = [], [], 0, 0

    def noisy(self):
        self.busy = Busy(self.crowd)

    def quiet(self):
        check('copies and points end', self.busy.ended())
        check('all of them were right', not self.busy.bad, self.busy.bad[:5])
        self.copies, self.points = self.copies + self.busy.copies, self.points + self.busy.points

    def on(self):
        self.took.append(attached.on())

    def round(self, number):
        print(f'== round {number}: {ROUNDS.get(number, plain).__name__}', flush=True)
        ROUNDS.get(number, plain)(self)
        swap.write('spoil', 1)      # nothing can use what a failed page held
        before = attached.number('mended')
        pages = self.crowd.shared()
        answers = [fail(frames.pop()) for page in pages[number::max(1, len(pages) // PAGES)][:PAGES] if len(frames := set(page.frames().values())) == 1]
        self.failed, self.rebuilt = self.failed + len(answers), self.rebuilt + answers.count(0)
        check('the pages that failed are rebuilt', len(answers) > 0 and not any(answers) and attached.number('mended') == before + len(answers), f'{answers}, {swap.read("account")}')
        self.gave.append(attached.off())
        check('the same processes', self.crowd.monitors <= set(monitors()))
        if number % 5 == 0:
            self.whole()

    def whole(self):
        wrong = self.crowd.wrong()
        check('every machine goes on and was never wrong', not wrong, wrong)


def another_patch(test):
    print('== another live patch comes that replaces all others', flush=True)
    to = tempfile.mkdtemp()
    for name, text in (('another.c', OTHER), ('Kbuild', 'obj-m := another.o\n')):
        with open(f'{to}/{name}', 'w') as file:
            file.write(text)
    subprocess.run(['make', '-s', '-C', f'/lib/modules/{os.uname().release}/build', f'M={to}', 'modules'], check=True)
    test.on()
    subprocess.run(['insmod', f'{to}/another.ko'], check=True)
    check('the repair lets go at once', (parameter('arm'), parameter('hooked'), parameter('alive')) == ('N', '0', '0'), (parameter('arm'), parameter('hooked'), parameter('alive')))
    check('Linux takes ours off', waited(lambda: not os.path.exists(attached.PATCH), 90))
    check('status says so', code('status') == 1)
    check('on is refused while it is there, with 3', code('on') == 3)
    test.whole()
    check('off takes the rest out', code('off') == 0 and not attached.loaded())
    with open('/sys/kernel/livepatch/another/enabled', 'w') as file:
        file.write('0')
    check('the other goes', waited(lambda: not os.path.exists('/sys/kernel/livepatch/another'), 90) and waited(lambda: not swap.unload('another'), 10))
    shutil.rmtree(to)
    test.on()
    test.gave.append(attached.off())


def main():
    options = argparse.ArgumentParser(usage=__doc__.split('usage: ')[1])
    options.add_argument('folder', nargs='?')
    options.add_argument('--rounds', type=int, default=20)
    options = options.parse_args()
    said, test = len(kernel_says()), Test()
    check('before: not attached, and off has nothing to do', code('status') == 1 and code('off') == 0)
    test.noisy()
    for number in range(1, options.rounds + 1):
        test.round(number)
    another_patch(test)
    test.quiet()
    test.whole()
    check('off twice: nothing to do', code('off') == 0)
    bad = trouble(kernel_says()[said:])
    check('Linux reports no trouble', not bad, bad[:5])
    looks = [count for count, _ in test.crowd.counts()]
    print(f'{len(test.took)} times on: {min(test.took):.1f} to {max(test.took):.1f} s, half of them under {statistics.median(test.took):.1f} (ten of them are the trial). '
          f'{len(test.gave)} times off: {min(test.gave):.1f} to {max(test.gave):.1f} s, half under {statistics.median(test.gave):.1f}')
    print(f'{test.rebuilt} of {test.failed} failed pages rebuilt. {test.copies} copies started and ended, {test.points} points taken. '
          f'The machines compared 16 MiB {sum(looks)} times: {looks}')
    print(f'test_attach: {len(failures)} failed: {failures}' if failures else 'test_attach: all good')
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
