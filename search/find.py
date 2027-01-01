"""Finds the words that cure a sick machine, by asking a runner, and writes a certificate.

The runner is any program that answers questions the way mixed/virtax_runner.py does: one JSON
object a line. The search knows what differs (pair.json) and what the runner says, nothing else."""
import itertools
import json
import random
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor

from search import search_proved

TIMES = 8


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
        first = self.process.stdout.readline()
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
        gone = answer['outcome'] == 'void' and 'programs run' in answer.get('why', '')
        return 'died' if gone else answer['outcome']

    def end(self):
        if self.process.poll() is None:
            self.process.stdin.close()
            self.process.wait(120)


def find(pair, runner, say=print, most=4000):
    """The certificate for this pair. The search gives up after `most` machines."""
    pages = {page['at']: page['words'] for page in pair['pages']}
    words = [at for page in pages.values() for at in page]
    tried, lock = {'trials': 0, 'void': 0}, threading.Lock()

    def trial(asked, base='sick', part='search'):
        outcome = runner.trial(asked, base, part)
        with lock:
            tried['trials'] += 1
            tried['void'] += outcome in ('void', 'died')
        return outcome

    say(f'{len(pages)} pages and {len(words)} words differ')
    known = {}
    if runner.ready.get('values'):
        for n in range(0, len(words), 5000):
            known.update((one['at'], (int(one['sick'], 16), int(one['healthy'], 16))) for one in runner.ask({'values': words[n:n + 5000]})['values'])

    def count(asked, base, outcome, part):
        with ThreadPoolExecutor(runner.ready['parallel']) as pool:
            return [list(pool.map(lambda one: trial(one, base, part), asked)).count(outcome), len(asked)]

    proofs = {}

    def proves(found):
        rest = [word for word in words if word not in found]
        others = [random.Random(n).sample(rest, min(len(found), len(rest))) for n in range(TIMES)]
        proof = {'cure': count([found] * TIMES, 'sick', 'healthy', 'cure'), 'reverse': count([found] * TIMES, 'healthy', 'sick', 'reverse'),
                 'random': count(others, 'sick', 'healthy', 'random')}
        proofs[tuple(found)] = proof
        return proof['cure'][0] == proof['reverse'][0] == TIMES and proof['random'][0] == 0

    found, holds = search_proved(pages, trial, proves, runner.ready['parallel'], say=say, values=known.get if known else None, most=most)
    certificate = {'version': 1, 'case': pair['case'], 'verdict': 'not-found', 'words': [], **tried,
                   'proof': {'cure': [0, 0], 'reverse': [0, 0], 'random': [0, 0]}, 'notes': []}
    if not found:
        certificate['notes'].append(f'no cure among the {certificate["trials"]} machines tried, neither in one place nor in words far apart. That does not show that there is none')
        return certificate

    values = {}
    if runner.ready.get('values'):
        values = {one['at']: one for one in runner.ask({'values': found})['values']}
    certificate.update(tried, verdict='found' if holds else 'refused', proof=proofs[tuple(found)], words=[
        {'at': at, 'sick': values.get(at, {}).get('sick', ''), 'healthy': values.get(at, {}).get('healthy', ''), 'name': ''} for at in found])
    if not holds:
        certificate['notes'].append('words that cure were found, but the proof does not hold every time')
    return certificate
