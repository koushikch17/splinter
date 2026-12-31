#!/usr/bin/env python3
"""Asks the runner real questions about Envoy. usage: test_qemu_runner.py WORD (the address the kit's own search found)"""
import json, os, random, signal, subprocess, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__)); W = int(sys.argv[1], 0); RUN = [sys.executable, HERE + '/qemu_runner.py']
bads = []
def check(what, ok, more=''):
    print('ok  ' if ok else 'FAIL', what, more, flush=True)
    if not ok: bads.append(what)
class Runner:
    def __init__(s, *a):
        s.p = subprocess.Popen(RUN + ['run', '--case', 'ev', *a], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True); s.ready = json.loads(s.p.stdout.readline())
    def ask(s, qs):
        for q in qs: s.p.stdin.write((q if isinstance(q, str) else json.dumps(q)) + '\n')
        s.p.stdin.flush(); return [json.loads(s.p.stdout.readline()) for _ in qs]
def qemus(pid): return subprocess.run(['pgrep', '-f', f'qemu-system.*trial-{pid}-'], capture_output=True, text=True).stdout.split()
out = tempfile.mkdtemp() + '/pair.json'; print(subprocess.run(RUN + ['pair', '--out', out], capture_output=True, text=True, check=True).stdout.strip())
pair = json.load(open(out)); words = [w for p in pair['pages'] for w in p['words']]; kinds = {p['kind'] for p in pair['pages']}
check('pair.json: version, memory, addresses, kinds', pair['version'] == 1 and pair['memory'] == 469762048 and all(p['at'] % 4096 == 0 and p['words'] and all(w % 8 == 0 and p['at'] <= w < p['at'] + 4096 for w in p['words']) for p in pair['pages']) and kinds <= {'user', 'slab', 'pagetable', 'kernel', 'file', 'unknown'}, str(kinds))
check('the known word is among them', W in words)
r = Runner('--parallel', '2'); check('ready line first', r.ready == dict(ready=True, parallel=2, values=True), str(r.ready))
rnd = random.Random(7); other = rnd.sample([w for w in words if w // 4096 != W // 4096], 6)
want = {}
def q(i, base, take, w): want[i] = w; return dict(id=i, base=base, take=take)
qs = [q(1, 'sick', [], 'sick'), q(2, 'sick', [], 'sick'), q(3, 'healthy', [], 'healthy'), q(4, 'healthy', [], 'healthy')]
qs += [q(10 + i, 'sick', [[W, 8]], 'healthy') for i in range(4)] + [q(20 + i, 'healthy', [[W, 8]], 'sick') for i in range(4)]
qs += [q(30, 'sick', [[p['at'], 4096] for p in pair['pages']], 'healthy')]
qs += [q(40, 'sick', [[W & ~4095, 4096]], 'void')]                       # the whole page kills Envoy: void, never sick
qs += [q(50 + i, 'sick', [[w, 8]], None) for i, w in enumerate(other)]   # may be sick or void, never healthy
got = {a['id']: a for a in r.ask(qs)}
check('every question answered once', set(got) == set(want) and len(got) == len(qs))
for i, w in want.items():
    if w: check(f'question {i}: {w}', got[i]['outcome'] == w, f"{got[i]['why']} {got[i]['ms']} ms")
rest = [got[50 + i]['outcome'] for i in range(6)]; check('six random other words never cure', 'healthy' not in rest, str(rest))
wrong = [dict(id=60, base='sick', take=[[W + 4, 8]]), dict(id=61, base='sick', take=[[pair['memory'], 8]]), dict(id=62, base='ill', take=[]), dict(id=63, base='sick', take=[[W, 0]]), dict(id=64, base='sick'), 'not json', dict(id=65, base='sick', take=[[-8, 8]])]
a = r.ask(wrong); check('wrong questions are void and say why', all(x['outcome'] == 'void' and x['why'].startswith('bad question') for x in a))
v = r.ask([dict(id=70, values=[W])])[0]; check('values', v == dict(id=70, values=[dict(at=W, sick='f' * 16, healthy='0' * 16)]), str(v))
sys.path.insert(0, HERE); from qemu_runner import values
class Fake: S = bytes.fromhex('efcdab8967452301'); H = bytes([1] + [0] * 7)
v = values(Fake, dict(id=1, values=[0]))['values'][0]; check('a value is written biggest digit first', v == dict(at=0, sick='0123456789abcdef', healthy='0000000000000001'), str(v))
r.p.stdin.close(); check('ends by itself when the questions end', r.p.wait(30) == 0)
for how in (signal.SIGTERM, signal.SIGKILL):
    r = Runner(); [r.p.stdin.write(json.dumps(dict(id=i, base='sick', take=[])) + '\n') for i in range(4)]; r.p.stdin.flush(); time.sleep(1.2)
    before = len(qemus(r.p.pid)); r.p.send_signal(how); r.p.wait(10); time.sleep(.5); check(f'{how.name}: no machine is left running', before > 0 and not qemus(r.p.pid), f'{before} were running')
Runner().p.stdin.close(); time.sleep(3); left = [d for d in os.listdir('/dev/shm/g3') if d.startswith('trial-')]; check('no folder is left behind', not left, str(left))
print('ALL GOOD' if not bads else f'{len(bads)} FAILED: {bads}'); sys.exit(bool(bads))
