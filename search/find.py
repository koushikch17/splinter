"""Finds the words that cure a sick machine, by asking a runner, and writes a certificate.

The runner is any program that answers questions the way mixed/virtax_runner.py does: one JSON
object a line. The search knows what differs (pair.json) and what the runner says, nothing else."""
import itertools
import json
import os
import random
import subprocess
import sys
import tempfile
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from search import search_proved

TIMES = 8
RUNNER = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'mixed', 'virtax_runner.py')


class RunnerEnded(Exception):
    """The runner did not start or stopped answering."""


def pieces(words):
    """The words as [address, length], neighbours together."""
    found = []
    for at in sorted(words):
        if found and sum(found[-1]) == at:
            found[-1][1] += 8
        else:
            found.append([at, 8])
    return found


class Runner:
    def __init__(self, command, wait=300):
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.numbers, self.lock, self.waiting, self.wait = itertools.count(1), threading.Lock(), {}, wait
        try:
            first = self.process.stdout.readline()
        except KeyboardInterrupt:
            if '--quick' in command:      # it reads the memories now, in the folder that is removed after this. Ctrl-C reached it too
                self.process.wait()
            raise
        if not first:
            raise RunnerEnded(f'the runner did not start: it ended with {self.process.wait()}')
        self.ready = json.loads(first)
        threading.Thread(target=self._listen, daemon=True).start()

    def _listen(self):
        for line in self.process.stdout:
            answer = json.loads(line)
            asked = self.waiting.pop(answer.get('id'), None)
            if asked:
                asked[1] = answer
                asked[0].set()
        for asked in list(self.waiting.values()):    # nobody answers these any more
            asked[0].set()

    def ask(self, question):
        asked = [threading.Event(), None]
        with self.lock:
            number = next(self.numbers)
            self.waiting[number] = asked
            try:
                self.process.stdin.write(json.dumps({'id': number, **question}) + '\n')
                self.process.stdin.flush()
            except OSError:
                raise RunnerEnded('the runner is gone') from None
        asked[0].wait(self.wait)
        if asked[1] is None:
            raise RunnerEnded('the runner gave no answer')
        return asked[1]

    def trial(self, words, base='sick', part='search'):
        """healthy, sick, void, or died: void because a program is gone while the machine still answers."""
        answer = self.ask({'base': base, 'take': pieces(words), 'part': part})
        if answer.get('dropped'):
            return 'dropped'
        gone = answer['outcome'] == 'void' and 'programs run' in answer.get('why', '')
        return 'died' if gone else answer['outcome']

    def drop(self):
        """Tells a runner with --quick that nobody waits for the answers to what was asked so far."""
        with self.lock:
            try:
                self.process.stdin.write(json.dumps({'drop': next(self.numbers)}) + '\n')
                self.process.stdin.flush()
            except OSError:
                raise RunnerEnded('the runner is gone') from None

    def end(self):
        if self.process.poll() is None:
            self.process.stdin.close()
            self.process.wait(120)


def find(pair, runner, say=print, most=4000):
    """The certificate for this pair. The search gives up after `most` machines."""
    pages = {page['at']: page['words'] for page in pair['pages']}
    words = [at for page in pages.values() for at in page]
    tried, lock = {'trials': 0, 'void': 0}, threading.Condition()
    quick, open_ones = runner.ready.get('quick'), []
    at_once = runner.ready['parallel'] + runner.ready.get('waiting', 0)

    def trial(asked, base='sick', part='search'):
        with lock:
            open_ones.append(1)
        outcome = 'dropped'
        try:
            outcome = runner.trial(asked, base, part)
        finally:
            with lock:
                open_ones.pop()
                tried['trials'] += outcome != 'dropped'
                tried['void'] += outcome in ('void', 'died')
                lock.notify_all()
        return outcome

    say(f'{len(pages)} pages and {len(words)} words differ')
    known = {}
    if runner.ready.get('values'):
        for n in range(0, len(words), 5000):
            known.update((one['at'], (int(one['sick'], 16), int(one['healthy'], 16))) for one in runner.ask({'values': words[n:n + 5000]})['values'])

    def count(asked, base, part):
        with ThreadPoolExecutor(at_once) as pool:
            return Counter(pool.map(lambda one: trial(one, base, part), asked))

    proofs, alone = {}, {}

    def proof_of(found):
        """Each set of words has one proof. To ask again after a failure would only give chance another try."""
        if tuple(found) in proofs:
            return proofs[tuple(found)]
        rest = [word for word in words if word not in found]
        others = [random.Random(n).sample(rest, min(len(found), len(rest))) for n in range(TIMES)]
        parts = [([found] * TIMES, 'sick', 'cure'), ([found] * TIMES, 'healthy', 'reverse'), (others, 'sick', 'random')]
        with ThreadPoolExecutor(len(parts) if quick else 1) as pool:     # one part after the other, or all at once
            proofs[tuple(found)] = {part[2]: seen for part, seen in zip(parts, pool.map(lambda part: count(*part), parts))}
        return proofs[tuple(found)]

    def proves(found):
        proof = proof_of(found)
        return proof['cure']['healthy'] == proof['reverse']['sick'] == TIMES and proof['random']['healthy'] == 0

    def needs_all(found):
        """Whether each word cures alone, and a healthy machine stays healthy with the sick values of all others. Every time:
        a proof that failed in one copy of eight is a doubt, and no sign that a word is missing."""
        alone[tuple(found)] = [{'at': at, 'cure': [proof_of([at])['cure']['healthy'], TIMES],
                                'without': [proof_of([word for word in found if word != at])['reverse']['healthy'], TIMES]} for at in found]
        return all(one['cure'][0] == one['without'][0] == TIMES for one in alone[tuple(found)])

    found, holds = search_proved(pages, trial, proves, at_once, say=say, values=known.get if known else None, most=most, needs_all=needs_all,
                                  **({'hurry': runner.drop} if quick else {}))
    with lock:
        lock.wait_for(lambda: not open_ones)      # with --quick, copies that nobody needs may still be ending: they count too
    certificate = {'version': 1, 'case': pair['case'], 'verdict': 'not-found', 'words': [], **tried,
                   'proof': {'cure': [0, 0], 'reverse': [0, 0], 'random': [0, 0]}, 'notes': []}
    if not found:
        certificate['notes'].append(f'no cure among the {certificate["trials"]} machines tried, neither in one place nor in words far apart. That does not show that there is none')
        return certificate

    values = {}
    if runner.ready.get('values'):
        values = {one['at']: one for one in runner.ask({'values': found})['values']}
    proof = {part: [proofs[tuple(found)][part][wanted], proofs[tuple(found)][part].total()] for part, wanted in (('cure', 'healthy'), ('reverse', 'sick'), ('random', 'healthy'))}
    certificate.update(tried, verdict='found' if holds else 'refused', proof=proof, words=[
        {'at': at, 'sick': values.get(at, {}).get('sick', ''), 'healthy': values.get(at, {}).get('healthy', ''), 'name': ''} for at in found])
    if holds and len(found) > 1 and tuple(found) in alone:
        certificate['alone'] = alone[tuple(found)]
        certificate['notes'].append('each of these words cures alone, and only together they are the whole change: without any one of them, the sick values of the others do not break a healthy machine')
    if not holds:
        certificate['notes'].append('words that cure were found, but the proof does not hold every time')
    return certificate


def find_quickly(healthy, sick, health, case='case', parallel=4, limit=10, most=4000, record=None, waiting=None, say=print):
    """(certificate, pair) as `splinter find` makes them, in less time: see --quick of mixed/virtax_runner.py and `hurry`
    of search.py. One runner does both the comparing and the asking."""
    with tempfile.TemporaryDirectory(dir='/var/tmp') as folder:
        order = [sys.executable, RUNNER, 'run', '--healthy', healthy, '--sick', sick, '--cache', folder, '--health', health, '--limit', str(limit),
                 '--parallel', str(parallel), '--quick', '--pair', f'{folder}/pair.json', '--case', case]
        order += [] if waiting is None else ['--waiting', str(waiting)]
        order += ['--record', record] if record else []
        runner = Runner(order)
        try:
            with open(f'{folder}/pair.json') as file:
                pair = json.load(file)
            return find(pair, runner, say, most), pair
        finally:
            runner.end()
