#!/usr/bin/env python3
"""Mixed machines in QEMU, asked one JSON object a line.

  qemu_runner.py pair --case ev --out pair.json     what differs between the two snapshots
  qemu_runner.py run  --case ev [--parallel 2]      one JSON question a line in, one answer a line out

The snapshots come first: setup.sh, t0.py, then mk.py CASE. Only answers go to stdout.
"values" answers with the two values of each word asked."""
import argparse, copy, ctypes, glob, json, os, queue, shutil, signal, struct, subprocess, sys, threading, time

KIT = os.environ.get('G3_DIR', '/tmp/g3')
sys.path.insert(0, KIT)
NAMES = {'ev': 'envoy', 'tn': 'envoy-held-connection'}
KINDS = {'anon': 'user', 'file': 'file', 'slab': 'slab', 'pagetable': 'pagetable', 'kernel-image': 'kernel'}
PROGRAMS = 2      # Envoy and Redis: with fewer alive the machine is broken by us, not sick
WAIT = 12         # seconds for the health check to answer before the machine counts as hung
LIBC = ctypes.CDLL(None)


class Child(subprocess.Popen):
    """A QEMU that dies with this runner, even if the runner is killed outright."""
    def __init__(self, *a, **k):
        super().__init__(*a, preexec_fn=lambda: LIBC.prctl(1, signal.SIGKILL), **k)


def load(case):
    import lib
    from cases import CS
    if case not in CS: sys.exit(f'no such case: {case}')
    for side in 'HS':
        if not os.path.exists(f'{lib.R}{side}-{case}/st'): sys.exit(f'no snapshots of {case}: run t0.py, then mk.py {case}')
    lib.subprocess.Popen = Child
    p = lib.Pair('H-' + case, 'S-' + case, *CS[case][3:], t=WAIT)
    p.procs = PROGRAMS
    return lib, p


def outcome(r):
    """The kit's word for a trial, as the contract's. A cure with a kernel oops is no cure."""
    if r == 'CURED': return 'healthy', ''
    if r == 'SICK': return 'sick', ''
    return 'void', r.lower()


def bad(q, size):
    """Why the question cannot be asked, or None."""
    if q.get('base') not in ('sick', 'healthy'): return 'base is neither sick nor healthy'
    take = q.get('take')
    if not isinstance(take, list): return 'take is not a list'
    for t in take:
        if not (isinstance(t, list) and len(t) == 2 and all(type(x) is int for x in t)): return 'take holds something other than [address, length]'
        at, n = t
        if at % 8 or n % 8 or n <= 0: return f'address {at} or length {n} is not a multiple of 8'
        if at < 0 or at + n > size: return f'address {at} is outside the memory'


def ask(p, q):
    t = time.time(); why = bad(q, len(p.S))
    if why: return dict(id=q.get('id'), outcome='void', why='bad question: ' + why, ms=0)
    other = p.H if q['base'] == 'sick' else p.S
    base = {} if q['base'] == 'sick' else dict(st=p.Hn, ram=p.Hn)
    out, why = outcome(p.trial([(at, other[at:at + n]) for at, n in q['take']], **base))
    return dict(id=q.get('id'), outcome=out, why=why, ms=round((time.time() - t) * 1000))


def values(p, q):
    size = len(p.S)
    if not (isinstance(q['values'], list) and all(type(a) is int and a % 8 == 0 and 0 <= a <= size - 8 for a in q['values'])):
        return dict(id=q.get('id'), outcome='void', why='bad question: values holds a wrong address', ms=0)
    word = lambda m, a: f'{struct.unpack_from("<Q", m, a)[0]:016x}'      # a number, biggest digit first
    return dict(id=q.get('id'), values=[dict(at=a, sick=word(p.S, a), healthy=word(p.H, a)) for a in q['values']])


def sweep(lib):
    """Removes the machines a runner that is gone left behind (448 MB each)."""
    for d in glob.glob(lib.R + 'trial-*'):
        pid = os.path.basename(d).split('-')[1]
        if pid.isdigit() and not os.path.exists('/proc/' + pid): shutil.rmtree(d, ignore_errors=True)


def run(o):
    say, sys.stdout = sys.stdout, sys.stderr                              # a stray print must not spoil the answers
    lib, p = load(o.case); sweep(lib)
    todo, lock = queue.Queue(), threading.Lock()

    def answer(a):
        with lock: print(json.dumps(a), file=say, flush=True)

    def work(mine):
        while (q := todo.get()) is not None:
            try: answer(ask(mine, q))
            except Exception as e: answer(dict(id=q.get('id'), outcome='void', why=f'runner: {e!r}'[:200], ms=0))

    def gone(*_):
        for d in glob.glob(f'{lib.R}trial-{os.getpid()}-*'): shutil.rmtree(d, ignore_errors=True)
        os._exit(1)                                                       # the machines die with this process
    signal.signal(signal.SIGTERM, gone); signal.signal(signal.SIGINT, gone)

    team = []
    for i in range(o.parallel):
        mine = copy.copy(p); mine.n = i * 10**9                           # each worker counts apart: no two share a folder
        team.append(threading.Thread(target=work, args=(mine,))); team[-1].start()
    answer(dict(ready=True, parallel=o.parallel, values=True))
    for line in sys.stdin:
        if not line.strip(): continue
        try:
            q = json.loads(line); assert isinstance(q, dict)
        except (ValueError, AssertionError): answer(dict(id=None, outcome='void', why='bad question: not a JSON object', ms=0)); continue
        if 'values' in q: answer(values(p, q))
        else: todo.put(q)
    for _ in team: todo.put(None)
    for t in team: t.join()


def pair(o):
    lib, p = load(o.case); kind = lib.kinds(p.S)
    pages = [dict(at=q, kind=KINDS.get(kind.get(q), 'unknown'), words=p.words([q])) for q in p.D]
    with open(o.out, 'w') as f: json.dump(dict(version=1, case=NAMES[o.case], memory=len(p.S), pages=pages), f)
    print(f'{len(pages)} pages and {sum(len(q["words"]) for q in pages)} words differ: {o.out}')


if __name__ == '__main__':
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('do', choices=['pair', 'run']); a.add_argument('--case', default='ev'); a.add_argument('--out', default='pair.json')
    a.add_argument('--parallel', type=int, default=int(os.environ.get('G3_WORKERS', 2)))
    o = a.parse_args()
    if o.parallel < 1: a.error('--parallel must be 1 or more')
    (pair if o.do == 'pair' else run)(o)
