#!/usr/bin/env python3
"""Asks the runner real questions on a real virtax: one value is planted, then swapped both ways.

usage: sudo -E env PATH=$PATH python3 test_virtax_runner.py     (after: . ~/splinter.env)
With --quick the same is asked of a runner with --quick. With --stops MINUTES only the last
part, where the runner is stopped in the middle of work, again and again for so long.
With --runner FILE another runner is asked, to compare.

A machine prints a text from its memory again and again. It is saved once while the
text ends in AAAAAAAA (healthy) and once while it ends in BBBBBBBB (sick)."""
import json
import os
import random
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections import Counter
from types import SimpleNamespace

from splinter_mix import DIRECTORY, Failed, capture, disk_from, end, start_id, vx, waited
from virtax_runner import Mixer, clean, judge, load_check, ours

HERE = os.path.dirname(os.path.abspath(__file__))
IMAGE = 'docker.io/library/busybox:1.37'
NAME = f'splinter-test{os.getpid()}'     # nothing of an earlier or another test has this name
SOURCE = f'{NAME}-source'
TIMES = 8
PROGRAM = 'printf "NUMBERS!00000000" > /dev/shm/n; printf "FLAG$(head -c 8 /dev/urandom | od -An -tx1 | tr -d " \\n")....AAAAAAAA" > /dev/shm/f; while :; do cat /dev/shm/f; echo; usleep 200000; done'
SET = 'printf BBBBBBBB | dd of=/dev/shm/f bs=8 seek=3 conv=notrunc 2>/dev/null; '
SET += r"printf '\357\315\253\211\147\105\043\001' | dd of=/dev/shm/n bs=8 seek=1 conv=notrunc 2>/dev/null"
QUICK = ['--quick'] * ('--quick' in sys.argv[1:])
STOPS = float(sys.argv[sys.argv.index('--stops') + 1]) if '--stops' in sys.argv else 0
RUNNER = os.path.abspath(sys.argv[sys.argv.index('--runner') + 1]) if '--runner' in sys.argv else f'{HERE}/virtax_runner.py'
NUMBER = 0x0123456789abcdef
A, B = '41' * 8, '42' * 8
failures = []
started = time.monotonic()
used = set()        # the disks our mixed machines were seen to have


def check(what, good, more=''):
    print('ok  ' if good else 'FAIL', f'{time.monotonic() - started:4.0f} s ', what, more, flush=True)
    if not good:
        failures.append(what)


class Runner:
    """The runner as the search uses it: questions into stdin, answers out of stdout."""

    def __init__(self, common, *more):
        self.log = tempfile.TemporaryFile('w+')
        order = [sys.executable, RUNNER, 'run', *common, '--health', f'{HERE}/health_planted.py', *QUICK, *more]
        self.process = subprocess.Popen(order, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log, text=True)
        self.begins = f'{NAME}-{self.process.pid}-'
        first = self.process.stdout.readline()
        self.ready = json.loads(first) if first else None

    def send(self, questions):
        for question in questions:
            self.process.stdin.write((question if isinstance(question, str) else json.dumps(question)) + '\n')
        self.process.stdin.flush()

    def ask(self, questions):
        self.send(questions)
        used.update(self.disks())
        return [json.loads(self.process.stdout.readline()) for _ in questions]

    def disks(self):
        return ours('disk', [self.begins])

    def close(self):
        """The end of the questions: how it ended, and what it said besides the answers."""
        self.process.stdin.close()
        extra = self.process.stdout.read()
        code = self.process.wait(60)
        self.log.seek(0)
        return code, extra, self.log.read()


def left():
    """Our machines and disks that still exist, besides the source machine."""
    found = ours('machine', [f'{NAME}-']) + ours('disk', [f'{NAME}-'])
    return [one for one in found if one not in ours('machine', [SOURCE]) + ours('disk', [SOURCE])]


def main():
    folder = tempfile.mkdtemp(prefix='splinter-', dir='/var/tmp')
    points, source = [], None
    try:
        disk = disk_from(IMAGE, SOURCE)
        source = vx('machine', 'create', disk, '--name', SOURCE, '--cpus', '1', '--memory', '512M', '--wait', '--', 'sh', '-c', PROGRAM)['id']
        time.sleep(1)
        points.append(capture(source, SOURCE + '-healthy'))
        vx('machine', 'exec', source, '--', 'sh', '-c', SET)
        time.sleep(1)
        points.append(capture(source, SOURCE + '-sick'))
        began = start_id(source)
        end(source)
        test(points, folder, began)
    finally:
        clean(f'{NAME}-')
        for point in points:
            vx('point', 'remove', point)
        shutil.rmtree(folder)
    points = [point for point in vx('point', 'list')['points'] if (point.get('name') or '').startswith(f'{NAME}-')]
    check('nothing is left: no machine, disk or point of ours', not left() and not points, left() + points)
    print(f'{len(failures)} failed: {failures}' if failures else 'all good', f'in {time.monotonic() - started:.0f} s')
    return bool(failures)


def test(points, folder, began):
    healthy, sick = points
    common = ['--healthy', healthy, '--sick', sick, '--cache', folder, '--name', NAME]
    out = folder + '/pair.json'
    subprocess.run([sys.executable, f'{HERE}/virtax_runner.py', 'pair', *common, '--case', 'planted', '--out', out], check=True, timeout=60)
    with open(out) as file:
        pair = json.load(file)
    memories = {}
    for name, point in (('healthy', healthy), ('sick', sick)):
        with open(f'{folder}/{point}.mem', 'rb') as file:
            memories[name] = file.read()
    h, s = memories['healthy'], memories['sick']
    pages = pair['pages']
    words = [at for page in pages for at in page['words']]
    check('pair.json is as the contract says',
          (pair['version'], pair['case'], pair['memory']) == (1, 'planted', len(s)) and all(
              page['at'] % 4096 == 0 and page['kind'] == 'unknown' and page['words']
              and all(at % 8 == 0 and at // 4096 == page['at'] // 4096 and h[at:at + 8] != s[at:at + 8] for at in page['words'])
              for page in pages), f'{len(pages)} pages and {len(words)} words differ')

    # The text is also left in buffers: the file's own page starts with it and holds nothing after it.
    text = [at for at in words if s[at - 24:at - 20] == b'FLAG' and h[at:at + 8] == b'A' * 8 and s[at:at + 8] == b'B' * 8]
    own = [at for at in text if at % 4096 == 24 and not any(h[at + 8:(at | 4095) + 1])]
    check('the planted word is in the pair', len(own) == 1)
    word = own[0]
    if STOPS:
        until, rounds = time.monotonic() + STOPS * 60, 0
        while time.monotonic() < until:
            stops(common, word)
            rounds += 1
        return check('the runner was stopped again and again', rounds > 0, f'{rounds} times by each of SIGINT, SIGTERM and SIGKILL')
    held = {at // 4096 for at in text}
    others = random.Random(3).sample([at for at in words if at // 4096 not in held], TIMES)

    runner = Runner(common, '--parallel', '6')
    check('ready line first', runner.ready == {'ready': True, 'parallel': 6, 'values': True, **({'quick': True, 'waiting': 12} if QUICK else {})}, runner.ready)
    questions(runner, word, others)
    wrong_questions(runner, word, pair['memory'])
    values(runner, word, words, memories)
    code, extra, _ = runner.close()
    check('it ends by itself when the questions end', code == 0 and not extra)
    broken(points, memories, began)
    stops(common, word)
    files = [name for name in os.listdir(DIRECTORY) if name.split('.')[0] in used]
    check('no mix file of ours is left', not files, f'{len(used)} disks looked at')


def told(answers):
    """How often each outcome came, and why."""
    return dict(Counter(f'{answer["outcome"]}: {answer["why"]}'.strip(': ') for answer in answers))


def questions(runner, word, others):
    # Each other word alone. One of them can wreck a machine, which is void, but none may cure.
    alone = runner.ask([{'id': number, 'base': 'sick', 'take': [[at, 8]]} for number, at in enumerate(others)])
    seen = Counter(answer['outcome'] for answer in alone)
    check('sick with one other word: never cured', len(alone) == TIMES and seen['healthy'] == 0, told(alone))
    # Half of the suspects at a time, as a search does it: only the half with the planted word cures.
    # A word that wrecks a machine alone would make its half void, so it is not in either half.
    harmless = [others[answer['id']] for answer in alone if answer['outcome'] == 'sick']
    check('enough of them are harmless', len(harmless) >= TIMES // 2, f'{len(harmless)} of {TIMES}')
    suspects = sorted([word, *harmless])
    with_word = [[at, 8] for at in suspects[:len(suspects) // 2]]
    without = [[at, 8] for at in suspects[len(suspects) // 2:]]
    if [word, 8] in without:
        with_word, without = without, with_word
    wanted = [('sick, nothing taken', 'sick', [], 'sick', TIMES), ('healthy, nothing taken', 'healthy', [], 'healthy', TIMES),
              ('sick with the healthy word', 'sick', [[word, 8]], 'healthy', TIMES),
              ('healthy with the sick word', 'healthy', [[word, 8]], 'sick', TIMES),
              ('sick with the half that has the word', 'sick', with_word, 'healthy', 3),
              ('sick with the other half', 'sick', without, 'sick', 3)]
    asked = [(name, base, take) for name, base, take, _, times in wanted for _ in range(times)]
    answers = runner.ask([{'id': number, 'base': base, 'take': take} for number, (_, base, take) in enumerate(asked)])
    check('every question is answered once', sorted(answer['id'] for answer in answers) == list(range(len(asked))))
    seen = {}
    for answer in answers:
        seen.setdefault(asked[answer['id']][0], Counter())[answer['outcome']] += 1
    for name, _, _, outcome, times in wanted:
        check(f'{name}: {outcome}, {times} of {times}', seen[name] == {outcome: times},
              told([answer for answer in answers if asked[answer['id']][0] == name]))


def wrong_questions(runner, word, size):
    wrong = ['not json', '[1]', {'id': 1, 'base': 'ill', 'take': []}, {'id': 2, 'base': 'sick'},
             {'id': 3, 'base': 'sick', 'take': [[size, 8]]}, {'id': 4, 'base': 'sick', 'take': [[size - 8, 16]]},
             {'id': 5, 'base': 'sick', 'take': [[-8, 8]]}, {'id': 6, 'base': 'sick', 'take': [[word + 4, 8]]},
             {'id': 7, 'base': 'sick', 'take': [[word, 4]]}, {'id': 8, 'base': 'sick', 'take': [[word, 0]]},
             {'id': 9, 'base': 'sick', 'take': [[word, 8], [word - 8, 16]]}, {'id': 10, 'base': 'sick', 'take': [['8', 8]]},
             {'id': 11, 'values': [word + 1]}, {'id': 12, 'values': [size]}, {'id': 13, 'values': 8}]
    answers = runner.ask(wrong)
    check('wrong questions are void and say why', all(
        answer['outcome'] == 'void' and answer['why'].startswith('bad question') for answer in answers), f'{len(wrong)} asked')
    after = runner.ask([{'id': 20, 'base': 'sick', 'take': [[word, 8]]}])[0]
    check('the runner goes on after wrong questions', (after['id'], after['outcome']) == (20, 'healthy'), after)


def values(runner, word, words, memories):
    s = memories['sick']
    planted = [at for at in words if s[at - 8:at] == b'NUMBERS!' and s[at:at + 8] == NUMBER.to_bytes(8, 'little')]
    check('the planted number is in the pair', bool(planted), f'{len(planted)} times')
    first, second = runner.ask([{'id': 30, 'values': [word, planted[0]]}])[0]['values']
    check('values of the planted word', first == {'at': word, 'sick': B, 'healthy': A}, first)
    check('a value is written biggest digit first',
          second == {'at': planted[0], 'sick': '0123456789abcdef', 'healthy': '30' * 8}, second)


def broken(points, memories, began):
    """A machine or a health check that does not work is void, never sick."""
    late = judge(lambda copy, limit: time.sleep(5), None, 0.2)
    raises = judge(lambda copy, limit: 1 / 0, None, 1)
    nonsense = judge(lambda copy, limit: 'dead', None, 1)
    check('a health check that is late, fails or talks nonsense is void', {late[0], raises[0], nonsense[0]} == {'void'}, (late[1], raises[1], nonsense[1]))
    mixer = Mixer({'healthy': points[0], 'sick': points[1]}, memories, load_check(f'{HERE}/health_planted.py'),
                  SimpleNamespace(limit=4, net=None), f'{NAME}-{os.getpid()}-')
    mixer.began = began
    wreck = [(page, b'\xff' * 64) for page in range(1 << 20, len(memories['sick']), 4096)]
    outcome, why = mixer.trial('sick', wreck)
    check('a wrecked machine is void', outcome == 'void', why)

    def crashes(copy, limit):
        # Linux is made to crash. virtax starts it again from its disk, where it is healthy.
        subprocess.run(['vx', 'machine', 'exec', copy.id, '--', 'sh', '-c', 'echo 1 > /proc/sys/kernel/sysrq; echo c > /proc/sysrq-trigger'],
                       capture_output=True, timeout=10)
        time.sleep(3)
        return planted(copy, limit - 4)
    planted = load_check(f'{HERE}/health_planted.py')
    mixer = Mixer({'healthy': points[0], 'sick': points[1]}, memories, crashes, SimpleNamespace(limit=12, net=None), f'{NAME}-{os.getpid()}-')
    mixer.began = began
    outcome, why = mixer.trial('sick', [])
    check('a machine that crashed and started again healthy is void, not cured', (outcome, why) == ('void', 'its Linux crashed and started again'), (outcome, why))


def threads(process):
    """Where Linux says each thread of a process is, and which signals it has not taken yet."""
    rows = []
    for thread in sorted(os.listdir(f'/proc/{process}/task'), key=int):
        try:
            with open(f'/proc/{process}/task/{thread}/status') as status, open(f'/proc/{process}/task/{thread}/syscall') as call:
                facts = dict(line.split(':', 1) for line in status)
                rows.append(f'{thread} {facts["State"].strip()}, system call {" ".join(call.read().split()[:2])}, signals '
                            + ', '.join(f'{name} {facts[name].strip()}' for name in ('SigPnd', 'ShdPnd', 'SigBlk', 'SigIgn')))
        except OSError:
            pass        # it just ended
    return rows


def stops(common, word):
    """The speed at 2, 4 and 6 at a time, each time with another way to be stopped in the middle of work."""
    for parallel, sign in ((2, signal.SIGINT), (4, signal.SIGTERM), (6, signal.SIGKILL)):
        runner = Runner(common, '--parallel', str(parallel))
        asked = [{'id': number, 'base': 'sick', 'take': [[word, 8]]} for number in range(parallel * 2)]
        begun = time.monotonic()
        answers = runner.ask(asked)
        took = time.monotonic() - begun
        check(f'{parallel} at a time: all cured', all(answer['outcome'] == 'healthy' for answer in answers),
              f'{len(asked) / took:.1f} mixed machines a second, {told(answers)}')
        # Enough work that it cannot be done before the signal, however fast the server is.
        runner.send([{'id': number, 'base': 'sick', 'take': [[word, 8]]} for number in range(parallel * 20)])
        time.sleep(1)
        running = waited(lambda: len(ours('machine', [runner.begins])), 5) or 0
        used.update(runner.disks())
        runner.process.send_signal(sign)
        try:
            runner.process.wait(60)
        except subprocess.TimeoutExpired:
            check(f'{sign.name}: the runner ends within 60 s', False, f'{running} were running, {len(left())} are left')
            print(*threads(runner.process.pid), sep='\n', flush=True)
            runner.process.kill()       # the next runner cleans up
            runner.process.wait(60)
            continue
        if sign != signal.SIGKILL:
            check(f'{sign.name} in the middle of work leaves nothing', running and not left(), f'{running} were running')
    # Nobody can clean up at a SIGKILL. The next runner does, and this one also has its points the wrong way round.
    behind = len(left())
    turned = ['--healthy', common[3], '--sick', common[1], *common[4:]]
    runner = Runner(turned, '--parallel', '2')
    code, _, said = runner.close()
    check('SIGKILL: the next runner cleans up', behind and not left(), f'{behind} machines and disks were left')
    check('points the wrong way round: no ready line, a clear message', runner.ready is None and code == 1 and 'not starting' in said,
          said.strip().splitlines()[-1])


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Failed as failed:
        sys.exit(f'test_virtax_runner: {failed}')
