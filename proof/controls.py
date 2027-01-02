#!/usr/bin/env python3
"""The controls: each shows that a claim of the long test could have failed. One mode, one new server.

usage: proof/run.sh proof/controls.py FOLDER MODE     (after the attach module and brains.py)

gate      the same bad code under the same machines and the same pages, once with the gate and once without.
          With it no machine may notice. Without it machines must find wrong bytes
byte      one byte in one machine's memory is changed from outside. That machine must find it, and no other
no-repair a shared page fails and becomes unreadable, as in a broken chip. With the repair all machines go on. Without it all must end
deaf      code that does not tell the repair what it does must be refused, by name
before    a page failed while virtax's own code ran. The takeover must be refused, and the machines go on
during    pages fail during the trial of our code, when nobody hears of failures yet. All machines go on, also one that starts then
          and asks for those pages, and the takeover is taken back. The same with a module that gives a failed page to nobody from
          the start: that new machine must not get through
going     pages fail all the time while it is given back, and machines start and end. Some of the pages are rebuilt, those after that
          stay as virtax's own code leaves them, and nobody may notice
switch    somebody takes our live patch off with Linux's own switch while the repair is on, without attach.py. The repair must let go by
          itself. Pages that fail then are virtax's own business, our module can leave, and it can be attached again
build     virtax_host is another build than the source gives, or than the module was made for. Each must be refused before anything is changed

Each ends with an error when the harm does not come, or when it comes where it must not."""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

import attached
import swap
from crowd import Busy, Crowd, byte_changed, copy_of
from common import check, counted, failures, kernel_says, trouble, whole
from splinter_mix import Failed, end, waited
from test_catch import fail, poisoned

NEXT_DOOR = 2      # of test_trial.FAULTS: it maps the page next door


def refail(pages, many=60):
    """Pages fail and are rebuilt, so that every machine must ask for them again: whoever answers now is the code on trial."""
    answers = [fail(frames.pop()) for page in pages[:many] if len(frames := set(page.frames().values())) == 1]
    return answers.count(0), len(answers)


def gate(folder, crowd):
    attached.on()
    attached.insmod(f'{folder}/odd{NEXT_DOOR}/virtax_brain_odd{NEXT_DOOR}.ko')
    bad, known = f'virtax_brain_odd{NEXT_DOOR}', crowd.compared()
    for way in 'YN':
        swap.write('check_trial', way)
        pages = crowd.shared(known)
        before = crowd.counts()
        refused, unsure = attached.number('pages_wrong'), attached.number('pages_unsure')
        attached.to(bad, trial=15000)
        print('     pages that failed meanwhile:', refail(pages), f'of {len(pages)}', flush=True)
        if way == 'Y':
            swap.settled(wait=30)
            check('with the gate: caught', (swap.read('last'), swap.read('brain')) == ('wrong', attached.BUILT_IN), f'{swap.read("wrong")}, {attached.number("pages_wrong") - refused} refused, {attached.number("pages_unsure") - unsure} not compared')
            wrong = crowd.wrong()
            check('with the gate no machine notices', not wrong, wrong)
        else:
            check('without the gate the module lets it answer', swap.read('state') == 'trial', swap.read('state'))
            found = waited(lambda: any(count and count[1] > was[1] for count, was in zip(crowd.counts(), before)), 60)
            counts = crowd.counts()
            check('WITHOUT THE GATE MACHINES FIND WRONG BYTES', bool(found), f'(looks, wrong): {counts}')
            if swap.read('state') == 'trial':
                swap.undo()
    swap.write('check_trial', 'Y')


def byte(folder, crowd):
    attached.on()
    check('nobody finds anything before', not (wrong := crowd.wrong()), wrong)
    which = 2
    at = byte_changed(crowd, which)
    found = waited(lambda: [number for number, count in enumerate(crowd.counts()) if count and count[1]], 60)
    counts = crowd.counts()
    check('ONE CHANGED BYTE IS FOUND', bool(found), f'at {at:#x}, in the monitor {sorted(crowd.monitors)[which]}; (looks, wrong): {counts}')
    check('and only by the machine that has it', len(found or []) == 1 and all(counts), counts)


def no_repair(folder, crowd):
    attached.on()
    swap.write('spoil', 1)
    pages = crowd.shared(crowd.compared())
    swap.write('unreadable', 1)
    check('with the repair the page is rebuilt', refail(pages, 1) == (1, 1))
    wrong = crowd.wrong()
    check('and all machines go on', not wrong, wrong)
    swap.write('protect', 0)
    said = len(kernel_says())
    refail(crowd.shared(crowd.compared())[7:], 1)
    gone = waited(lambda: not any(counted(each) for each in crowd.machines), 30)
    left = sum(bool(counted(each)) for each in crowd.machines)
    check('WITHOUT THE REPAIR ALL MACHINES END', bool(gone), f'{len(crowd.machines) - left} of {len(crowd.machines)}; {[line for line in kernel_says()[said:] if "Memory failure" in line][:2]}')
    swap.write('unreadable', 0)
    swap.write('protect', 1)
    if attached.failed_before():
        try:
            attached.tool('off')
            check('a lost page in memory is not given to the next machine without a word', False, attached.failed_before())
        except attached.Refused as refused:
            check('a lost page in memory is not given to the next machine without a word', refused.code == 3 and attached.loaded(), refused.code)
        attached.off('--lost')


def deaf(folder, crowd):
    attached.on()
    said = len(kernel_says())
    try:
        attached.insmod(f'{folder}/deaf/virtax_brain_deaf.ko')
        taken = 'it was taken'
    except attached.Refused as refused:
        taken = ''
        print('    ', refused)
    lines = [line for line in kernel_says()[said:] if 'refused brain virtax_brain_deaf' in line]
    check('CODE WITHOUT THE CALLS OF THE REPAIR IS REFUSED', not taken and not attached.loaded('virtax_brain_deaf'), taken)
    check('and the missing call is named', any('calls of virtax_repair_' in line for line in lines), lines)
    check('the machines go on', not (wrong := crowd.wrong()), wrong)


def before(folder, crowd):
    # Linux marks it and leaves it there: the chip is well, so virtax's own code goes on giving it to machines.
    page = crowd.shared()[11]
    answer = fail(page.frame)
    check("on virtax's own code the page is marked as failed", poisoned(page.frame), f'Linux said {answer}')
    check('and the machines read on', not (wrong := crowd.wrong()), wrong)
    why = refusal()
    check('A PAGE THAT FAILED BEFORE STOPS THE TAKEOVER', bool(why), why or 'it was taken over, and the next machine that asks for the page ends')
    check('attach.py ends with 3: refused, and nothing is changed', why and why.code == 3 and not attached.loaded(), why and why.code)
    check('the machines go on', not (wrong := crowd.wrong()), wrong)


def refusal(**more):
    """What attach.py refuses `on` with, or None when it takes the module over."""
    try:
        attached.tool('on', **more)
    except attached.Refused as refused:
        return refused
    return None


def fail_in_trial(crowd, name):
    """Takes over, and lets seven pages fail while our code is on trial. Then a machine starts that asks for them.
    What attach.py said, whether that machine got the memory of the point, and how many pages the gate says it did not compare."""
    pages, said = crowd.shared(crowd.compared())[:7], []
    was = [page.contents() for page in pages]
    order = threading.Thread(target=lambda: said.append(refusal()))
    order.start()
    on_trial = waited(lambda: attached.loaded() and swap.read('state') == 'trial', 60)
    answers, new, unsure = [fail(page.frame) for page in pages], None, attached.number('pages_unsure')
    try:
        new = copy_of(crowd.point, name)
        through = bool(waited(lambda: whole(new), 6))
    except Failed as failed:
        through = False
        print('     the new machine:', failed)
    in_time = attached.loaded() and swap.read('state') == 'trial'
    unsure = attached.number('pages_unsure') - unsure if in_time else 0
    order.join()
    check(f'{name}: all that was during the trial', on_trial and in_time and len(pages) == 7 and all(answers) and all(poisoned(page.frame) for page in pages),
          f'Linux said {answers}')
    same = all(page.contents() == before for page, before in zip(pages, was))
    check(f'{name}: those who had the pages still read the same there', same)
    if new:
        end(new)
    return said[0], through, unsure


def during(folder, crowd):
    attached.build()
    why, through, unsure = fail_in_trial(crowd, 'during')
    check('A MACHINE THAT ASKS FOR PAGES THAT FAILED IN THE TRIAL GETS THEM, AS FROM VIRTAX', through)
    check('the gate says that it compared none of them', unsure >= 7, f'{unsure} not compared')
    check('the takeover is refused, as those pages would not be protected', bool(why) and 'failed' in str(why), why)
    check('attach.py ends with 3: all was taken back', why and why.code == 3 and not attached.loaded(), why and why.code)
    wrong = crowd.wrong()
    check('the machines go on, in the same processes', not wrong, wrong)
    crowd.end()
    if wrong or attached.loaded():
        return
    attached.insmod(f'{folder}/minds/{attached.NAME}.ko')
    attached.patched()
    check('the failed pages went with their machines', waited(lambda: attached.failed_before() == 0, 60), attached.failed_before())
    second = Crowd('proof-minds')
    why, through, _ = fail_in_trial(second, 'minds')
    check('WITH A MODULE THAT GIVES THEM TO NOBODY THAT MACHINE DOES NOT GET THROUGH', not through)
    check('and it is taken back too', bool(why) and not attached.loaded(), why)
    try:
        after = copy_of(second.point, 'minds-after')
        check('from virtax a new machine gets them again, so nothing else kept the last one out', waited(lambda: whole(after), 15))
        end(after)
    except Failed as failed:
        check('from virtax a new machine gets them again, so nothing else kept the last one out', False, failed)


def going(folder, crowd):
    attached.build()
    for number in range(3):
        crowd = crowd or Crowd(f'proof-{number}')
        attached.on()
        swap.write('spoil', 1)      # what is rebuilt does not come from the old page
        pages, done, over, seldom = crowd.shared(crowd.compared()), [], threading.Event(), threading.Event()
        was = [next(iter(page.contents().values())) for page in pages]

        def failing():
            for page in pages:
                if over.is_set():
                    break
                done.append((time.monotonic(), fail(page.frame)))
                # Close together while the repair goes off. Not for longer: Linux writes lines for each to a slow console, and that
                # thread of Linux then takes half a minute to change over.
                time.sleep(0.03 if seldom.is_set() else 0.003)
        busy, thread = Busy(crowd), threading.Thread(target=failing)
        thread.start()
        time.sleep(1)
        threading.Timer(1.5, seldom.set).start()
        began = time.monotonic()
        attached.off()
        ended = time.monotonic()
        time.sleep(0.5)
        over.set()
        thread.join()
        good = busy.ended() and busy.copies > 1 and not busy.bad
        failed = pages[:len(done)]
        stayed = sum(poisoned(page.frame) and set(page.frames().values()) == {page.frame} for page in failed)
        meanwhile = sum(began < at < ended for at, _ in done)
        check('PAGES FAILED BEFORE, WHILE AND AFTER THE REPAIR WENT OFF', 0 < stayed < len(done) and meanwhile > 50 and done[-1][0] > ended,
              f'{len(done)} failed, {meanwhile} of them while it was given back; {len(done) - stayed} were rebuilt, {stayed} stayed as virtax leaves them')
        # Nobody writes to the 16 MiB, so each machine must have there what was there before.
        odd = [hex(page.at) for page, before in zip(failed, was) if set(page.contents().values()) != {before}]
        check('every machine has the same there as before', not odd, odd[:5])
        check('the copies that started meanwhile were right', good, f'{busy.copies} copies {busy.bad[:3]}')
        check('the machines go on', not (wrong := crowd.wrong()), wrong)
        if failures:
            return
        crowd.end()
        crowd = None


def switch(folder, crowd):
    attached.on()
    pages = crowd.shared(crowd.compared())
    check('the repair is on', fail(pages[0].frame) == 0 and attached.number('mended') == 1)
    with open(f'{attached.PATCH}/enabled', 'w') as file:
        file.write('0')
    check('THE REPAIR IS OFF, THOUGH NOBODY ASKED IT TO', swap.read('arm') == 'N' and attached.number('spare_pages') == 0,
          f'{swap.read("arm")}, {attached.number("spare_pages")} spares')
    check('every task is back in virtax\'s own code', waited(lambda: not os.path.exists(attached.PATCH), 60))
    # Linux holds on to it for a moment longer than its folder is there.
    check('our module leaves', waited(lambda: subprocess.run(['rmmod', attached.NAME], capture_output=True).returncode == 0, 15))
    answers = [fail(page.frame) for page in pages[1:8]]
    check('pages that fail now are not touched by us', all(poisoned(page.frame) for page in pages[1:8]), answers)
    check('the machines go on', not (wrong := crowd.wrong()), wrong)
    crowd.end()
    again = Crowd('switched')
    try:
        attached.on()
        check('it can be attached again, and repairs', fail(again.shared(again.compared())[0].frame) == 0 and attached.number('mended') == 1)
        attached.off()
        check('the new machines go on', not (wrong := again.wrong()), wrong)
    finally:
        again.end()


def build(folder, crowd):
    with tempfile.TemporaryDirectory() as to:
        # A source that gives another build: the same one with a word more.
        source = next(f'/usr/src/{name}' for name in sorted(os.listdir('/usr/src'), reverse=True) if name.startswith('virtax-host-'))
        shutil.copytree(source, f'{to}/source')
        with open(f'{to}/source/c/heap.c', 'a') as file:
            file.write('\nconst char virtax_another[] = "another build";\n')
        said = len(kernel_says())
        why = refusal(SOURCE=f'{to}/source', VIRTAX_ATTACH_BUILDS=f'{to}/builds')
        check('A SOURCE THAT GIVES ANOTHER BUILD THAN THE ONE THAT RUNS IS REFUSED', bool(why) and 'we do not know its code' in str(why), why)
        check('attach.py ends with 3, and Linux was not asked for anything', why and why.code == 3 and not attached.loaded()
              and not [line for line in kernel_says()[said:] if attached.NAME in line], why and why.code)
    said = len(kernel_says())
    ran = subprocess.run(['insmod', f'{folder}/other/{attached.NAME}.ko'], capture_output=True, text=True)
    lines = [line for line in kernel_says()[said:] if attached.NAME in line]
    check('A MODULE MADE FOR ANOTHER BUILD REFUSES BY ITSELF', ran.returncode != 0 and not attached.loaded(), ran.stderr.strip())
    check('it says that the build differs', any('was made for' in line for line in lines), lines)
    check('and no function was sent elsewhere', not os.path.exists(attached.PATCH) and not any('enabling patch' in line for line in lines), lines)
    check('the machines go on', not (wrong := crowd.wrong()), wrong)
    attached.on()      # the right one still goes in, so the refusal was not for another reason
    check('the one for this build is taken', attached.loaded())


MODES = {'gate': gate, 'byte': byte, 'no-repair': no_repair, 'deaf': deaf, 'before': before, 'during': during, 'going': going, 'switch': switch, 'build': build}


def main():
    options = argparse.ArgumentParser(usage=__doc__.split('usage: ')[1])
    options.add_argument('folder')
    options.add_argument('mode', choices=MODES)
    options = options.parse_args()
    said, crowd = len(kernel_says()), Crowd()
    MODES[options.mode](os.path.abspath(options.folder), crowd)
    if attached.loaded() and not failures:
        check('it is given back', attached.off() > 0)
    bad = trouble(kernel_says()[said:])
    check('Linux reports no trouble', not bad, bad[:5])
    print(f'{options.mode}: {len(failures)} failed: {failures}' if failures else f'{options.mode}: all good')
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
