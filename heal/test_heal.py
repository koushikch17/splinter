#!/usr/bin/env python3
"""Tests the Heal order on a real running virtax machine.

usage: sudo -E env PATH=$PATH python3 heal/test_heal.py [--storage]     (after: . ~/splinter.env)

Needs python3-grpcio, python3-protobuf and protoc, and virtax's source in VIRTAX_DIR (~/virtax).
--storage also stops virtax's storage server for a moment: only on a server you can spare."""
import glob
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

import grpc

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'mixed'))
from splinter_mix import WORD, Copy, capture, differing, end, memory_of, vx, waited

SOURCE = os.environ.get('VIRTAX_DIR', os.path.expanduser('~/virtax'))
IMAGE = 'docker.io/library/busybox:1.37'
# Two processors, one of them always writing to the disk and reading it back.
PROGRAM = '''printf "FLAG$(head -c 8 /dev/urandom | od -An -tx1 | tr -d ' \\n')....AAAAAAAA" > /dev/shm/f
(n=0; while :; do head -c 262144 /dev/urandom > /a; cp /a /b; sync; echo 3 > /proc/sys/vm/drop_caches; n=$((n+1)); cmp -s /a /b && echo "DISK good $n" || echo "DISK bad $n"; done) &
c=0; while :; do c=$((c+1)); echo "$c $(cat /dev/shm/f)"; usleep 20000; done'''
SET = 'printf {0} | dd of=/dev/shm/f bs=8 seek=3 conv=notrunc 2>/dev/null'
failures = []


def check(what, good, more=''):
    print('ok  ' if good else 'FAIL', what, more, flush=True)
    if not good:
        failures.append(what)


def messages():
    """The messages of virtax's own vmm.proto."""
    out = tempfile.mkdtemp()
    for root in (f'{SOURCE}/machine/proto', f'{SOURCE}/worker/vmm/proto'):
        shutil.copytree(root, out, dirs_exist_ok=True)
    files = glob.glob(f'{out}/**/*.proto', recursive=True)
    # An order and its answer are both called Seen, which protoc takes for one name.
    with open(f'{out}/virtax/vmm/vmm.proto', 'r+') as file:
        text = file.read().replace('returns (Seen)', 'returns (.virtax.vmm.Seen)')
        file.seek(0)
        file.write(text)
    subprocess.run(['protoc', f'-I{out}', f'--python_out={out}', *files], check=True)
    sys.path.insert(0, out)
    from virtax.vmm import vmm_pb2
    return vmm_pb2


pb = messages()


class Monitor:
    """The program that runs one machine, asked over its own socket."""

    def __init__(self, path):
        channel = grpc.insecure_channel(f'unix:{path}', options=[('grpc.default_authority', 'localhost')])
        for method in pb.DESCRIPTOR.services_by_name['Vmm'].methods:
            if method.name in ('Holding', 'Heal', 'Pause', 'Resume'):
                answer = getattr(pb, method.output_type.name)
                setattr(self, method.name, channel.unary_unary(
                    f'/{method.containing_service.full_name}/{method.name}',
                    request_serializer=lambda message: message.SerializeToString(), response_deserializer=answer.FromString))


def monitor(machine):
    """The monitor that runs this machine."""
    for path in glob.glob('/run/virtax/vmm/*.sock'):
        stub = Monitor(path)
        try:
            if stub.Holding(pb.HoldingRequest(), timeout=3).busy.holding.id == machine:
                return stub
        except grpc.RpcError:
            pass
    sys.exit(f'test_heal: no monitor holds {machine}')


def heal(stub, *words):
    return stub.Heal(pb.HealRequest(words=[pb.HealWord(at=at, expect=expect, write=write) for at, expect, write in words]), timeout=20)


def refused(stub, *words):
    """What the order was refused with, or None."""
    try:
        heal(stub, *words)
    except grpc.RpcError as error:
        return error.code().name
    return None


def lines(machine):
    return subprocess.run(['vx', 'machine', 'logs', machine], capture_output=True, text=True, errors='replace', timeout=10).stdout.splitlines()


def flags(machine):
    return [(int(line.split()[0]), line.split()[1]) for line in lines(machine) if ' FLAG' in line and line.split()[0].isdigit()]


def now(machine, letter=None):
    """The letter the machine prints now; waits a little for `letter`."""
    seen = flags(machine)[-1][0]
    new = waited(lambda: [f for f in flags(machine) if f[0] > seen + 3 and (letter is None or f[1][-1] == letter)], 5)
    return new[-1][1][-1] if new else flags(machine)[-1][1][-1]


def main():
    disk = vx('disk', 'from-image', IMAGE, '--name', 'heal-test')['id']
    vx('disk', 'wait', disk, wait=120)
    machine = vx('machine', 'create', disk, '--name', 'heal-test', '--cpus', '2', '--memory', '512M', '--wait', '--', 'sh', '-c', PROGRAM)['id']
    points = []
    try:
        time.sleep(1)
        points.append(capture(machine, 'heal-healthy'))
        vx('machine', 'exec', machine, '--', 'sh', '-c', SET.format('BBBBBBBB'))
        time.sleep(1)
        points.append(capture(machine, 'heal-sick'))
        test(machine, *points)
    finally:
        end(machine)
        for point in points:
            vx('point', 'remove', point)
    print(f'{len(failures)} failed: {failures}' if failures else 'all good')
    return bool(failures)


def test(machine, healthy, sick):
    h, s = memory_of(healthy, 'heal-memory'), memory_of(sick, 'heal-memory')
    a, b = b'A' * WORD, b'B' * WORD
    words = [at for page in differing(h, s).values() for at in page]
    own = [at for at in words if at % 4096 == 24 and s[at - 24:at - 20] == b'FLAG' and h[at:at + WORD] == a and s[at:at + WORD] == b
           and not any(h[at + WORD:(at | 4095) + 1])]
    check('the planted word is found', len(own) == 1, f'{len(words)} words differ')
    at, A, B = own[0], int.from_bytes(a, 'little'), int.from_bytes(b, 'little')
    stub = monitor(machine)
    check('the running machine is sick', now(machine) == 'B')

    # Wrong orders first: none may change anything.
    answer = heal(stub, (at, A, B))
    check('a word that holds another value is refused, with the value found', not answer.healed and [(d.at, d.found) for d in answer.differing] == [(at, B)])
    answer = heal(stub, (at, B, A), (at + 8, 1, 2))
    check('two words, one of them wrong: neither is written', not answer.healed and [d.at for d in answer.differing] == [at + 8] and now(machine) == 'B')
    for what, order in (('an address outside the memory', (1 << 40, 0, 0)), ('an address that is no word', (at + 4, 0, 0))):
        check(f'{what} is refused', refused(stub, (at, B, A), order) == 'INVALID_ARGUMENT', now(machine))
    check('still sick after every wrong order', now(machine) == 'B')

    # The heal, and back.
    answer = heal(stub, (at, B, A))
    check('healed while it runs', answer.healed and now(machine, 'A') == 'A', f'held {answer.held_us} us')
    back = heal(stub, *((word.at, word.expect, word.write) for word in answer.undo))
    check('the undo it gave makes it sick again', back.healed and now(machine, 'B') == 'B')
    check('healed a second time', heal(stub, (at, B, A)).healed and now(machine, 'A') == 'A')

    # Many heals of a busy machine.
    held, whole = [], []
    for turn in range(200):
        started = time.monotonic()
        answer = heal(stub, (at, B, A) if turn % 2 else (at, A, B))
        whole.append((time.monotonic() - started) * 1e6)
        held.append(answer.held_us)
        if not answer.healed:
            break
        time.sleep(0.02)
    check('200 heals in a row all done', len(held) == 200 and now(machine, 'A') == 'A')
    held.sort()
    print(f'     held, microseconds: median {statistics.median(held):.0f}, 99 of 100 under {held[int(len(held) * 0.99) - 1]}, longest {held[-1]}; '
          f'whole order as asked: median {statistics.median(whole):.0f}, longest {max(whole):.0f}')
    many = [(at, A, B)] + [(at + 8 * n, 0, 0) for n in range(1, 64)]
    answer = heal(stub, *many)
    check('64 words in one heal', answer.healed and len(answer.undo) == 64, f'held {answer.held_us} us')
    check('65 words are refused', refused(stub, *many, (at + 512, 0, 0)) == 'INVALID_ARGUMENT')
    with ThreadPoolExecutor(4) as pool:
        asked = list(pool.map(lambda _: heal(stub, (at, B, A)).healed, range(4)))
    check('four heals at the same moment: one is done, three find it changed', sorted(asked) == [False, False, False, True] and now(machine, 'A') == 'A')

    # The machine itself: one run, nothing missed, its disk sound.
    seen, last = flags(machine), lines(machine)
    counts = [count for count, _ in seen]
    check('it never restarted and missed no count', counts == list(range(counts[0], counts[0] + len(counts))) and len({text[:20] for _, text in seen}) == 1, f'{len(counts)} counts')
    disk = [line for line in last if line.startswith('DISK')]
    check('its disk stayed sound under writes', len(disk) > 5 and all('good' in line for line in disk), f'{len(disk)} checks')

    command(machine, at, A, B)

    stub.Pause(pb.PauseRequest(), timeout=10)
    check('a paused machine is refused', refused(stub, (at, A, B)) is not None, refused(stub, (at, A, B)))
    stub.Resume(pb.ResumeRequest(), timeout=10)
    check('and goes on, unchanged, when resumed', now(machine) == 'A')
    if '--storage' in sys.argv:
        storage(machine, stub, at, A, B)


def command(machine, at, A, B):
    """The same through virtax: vx, a control node, the worker, the monitor."""
    def ask(*words, machine=machine):
        ran = subprocess.run(['vx', '--json', 'machine', 'heal', machine, *words], capture_output=True, text=True, timeout=40)
        return ran.returncode, (ran.stdout + ran.stderr).strip()

    sick, cure = f'{at}:{A:016x}:{B:016x}', f'{at}:{B:016x}:{A:016x}'
    undo = os.path.join(tempfile.mkdtemp(), 'undo.json')
    code, said = ask(sick, '--undo', undo)
    check('vx machine heal writes the word', code == 0 and now(machine, 'B') == 'B', said)
    code, said = ask(sick)
    check('vx: the same order again says it is there already', code == 0 and 'already' in said)
    code, said = ask(f'{at}:{A:016x}:{0:016x}')
    check('vx: a wrong value is refused and changes nothing', code == 4 and f'{B:016x}' in said and now(machine) == 'B')
    code, said = ask('--words', undo)
    check('vx: the undo file takes it back', code == 0 and now(machine, 'A') == 'A', said)
    check('vx: no such machine is said', ask(cure, machine='mch_none')[0] == 3)
    environment = {**os.environ, 'VIRTAX_API_KEY': 'wrong'}
    ran = subprocess.run(['vx', 'machine', 'heal', machine, sick], capture_output=True, text=True, timeout=40, env=environment)
    check('vx: a wrong key is refused', ran.returncode == 6 and now(machine) == 'A', f'exit {ran.returncode}')

    # A save after a heal must hold what the heal wrote, not what was saved before it.
    ask(sick)
    point = capture(machine, 'heal-after')
    try:
        check('a point captured after the heal holds the new value', memory_of(point, 'heal-memory')[at:at + WORD] == B.to_bytes(WORD, 'little'))
        with Copy(point, 'heal-copy') as copy:
            check('a machine carried on from that point runs with it', copy.running and now(copy.id, 'B') == 'B')
    finally:
        vx('point', 'remove', point)
    check('and is healed again', ask(cure)[0] == 0 and now(machine, 'A') == 'A')


def storage(machine, stub, at, A, B):
    """The storage server is away while the machine is healed."""
    def phase():
        busy = stub.Holding(pb.HoldingRequest(), timeout=5).busy
        return busy.DESCRIPTOR.fields_by_name['phase'].enum_type.values_by_number[busy.phase].name

    def disk():
        return [line for line in lines(machine) if line.startswith('DISK')]

    subprocess.run(['systemctl', 'stop', 'virtax-storage'], check=True)
    try:
        answer = heal(stub, (at, A, B))
        check('storage away: healed, the lost disk is named, the machine stays paused',
              answer.healed and list(answer.lost) == ['boot'] and phase().endswith('PAUSED'), f'{phase()}, held {answer.held_us} us')
    finally:
        subprocess.run(['systemctl', 'start', 'virtax-storage'], check=True)
    # Nobody resumes it here: virtax joins the disk again and lets it run.
    started = time.monotonic()
    check('storage back: virtax lets it run again', waited(lambda: phase().endswith('RUNNING'), 20), f'{phase()} after {time.monotonic() - started:.1f} s')
    before = len(disk())
    check('with the word it was given', now(machine, 'B') == 'B')
    later = waited(lambda: disk()[before + 2:], 10)
    check('and its disk is sound', bool(later) and all('good' in line for line in disk()))


if __name__ == '__main__':
    sys.exit(main())
