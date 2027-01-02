#!/usr/bin/env python3
"""Breaks a heal off at every step, by killing one of the programs that take part, and looks at the machine after it.

usage: sudo -E env PATH=$PATH python3 judge/cut/cut.py order vx|control|worker|monitor --out FILE      one `vx machine heal`
       ... cut.py chain safe_heal|splinter|vx-before|vx-after|control|worker|monitor --out FILE        the whole of safe_heal
       ... cut.py broken --out FILE                                                                   heals made wrong on purpose
       ... cut.py already --out FILE                                                                  what vx says to an order that changes nothing

Needs gdb. The machine is the one of envoy/, sick with issue 50320, and 63 words more are made wrong in it, so the
heal has 64 words, the most one may have. Each cut gets a fresh copy of it, and the question after each is the same:
are the 64 words all old or all new, does the machine still run with everything it had, can the heal be asked again,
and is anything left behind? See README.md for the steps."""
import argparse
import fcntl
import json
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TOP = os.path.join(HERE, '..', '..')
for folder in ('mixed', 'envoy', 'search', 'heal'):
    sys.path.insert(0, os.path.join(TOP, folder))
from envoy_machine import health, make, pair, tool
from splinter_mix import DIRECTORY, Copy, Failed, capture, memory_of, start_id, vx, waited
from virtax_runner import clean, remove_lost_files

PAGE, WORDS, PAGES = 4096, 8, 8       # 64 places in 8 pages, of which 63 are used
LATER = 20
NAME = f'cut-{os.getpid()}-'
VX = shutil.which('vx')
PROGRAMS = {'control': '/usr/local/bin/virtax-control', 'worker': '/usr/local/bin/virtax-worker', 'monitor': '/usr/local/bin/virtax-vmm', 'vx': VX}
# Places in the programs, by what must be in the name that the compiler gave them.
CODE = {
    'control has the order': ('control', ['ProstDecoder', '7machine11HealRequest', '6decode']),
    'worker has the order': ('worker', ['ProstDecoder', '5proto11HealRequest', '6decode']),
    'monitor has the order, the machine runs': ('monitor', ['_vmm2vmNtB5_2Vm5pause']),
    'machine held, nothing read': ('monitor', ['_vmm2vmNtB5_2Vm4heal']),
    'all written, machine still held': ('monitor', ['_vmm2vmNtB5_2Vm6resume']),
    'machine runs again, nothing told': ('monitor', ['6orders4heal8answered']),
    'worker has the answer': ('worker', ['ProstDecoder', '5proto10HealAnswer', '6decode']),
    'control has the answer': ('control', ['ProstDecoder', '5proto10HealAnswer', '6decode']),
    'vx has the answer': ('vx', ['ProstDecoder', '7machine10HealAnswer', '6decode']),
}
WATCHER = r'''
my ($sick, $well) = map { local (@ARGV, $/) = ("/srv/$_"); substr <>, 0, %d } "sick.row", "well.row";
my ($looks, $mixed, $before) = (0, 0, 0);
while (1) {
    open my $row, "<", "/dev/shm/row"; sysread $row, my $now, %d; close $row;
    my $mix = $now ne $sick && $now ne $well;
    $looks++; $mixed++ if $mix && $before; $before = $mix;      # one look may fall on both sides of a pause, two cannot
    open my $out, ">", "/dev/shm/seen.new"; print $out "$looks $mixed\n"; close $out; rename "/dev/shm/seen.new", "/dev/shm/seen";
    select undef, undef, undef, 0.002;
}''' % (PAGE * PAGES, PAGE * PAGES)
began = time.monotonic()


def say(*words):
    print(f'{time.monotonic() - began:5.0f} s', *words, flush=True)


# ---- the machine, and its 64 words ----

def rows():
    """Eight pages with the sick and with the healthy values; only the 63 words differ. And the places of the words."""
    made = random.Random(64)
    page = [made.randbytes(PAGE) for _ in range(PAGES)]
    places = [(n, 8 * made.randrange(PAGE // 8 // WORDS) + 8 * (PAGE // 8 // WORDS) * m) for n in range(PAGES) for m in range(WORDS)][:-1]
    well, sick = bytearray(b''.join(page)), bytearray(b''.join(page))
    for n, off in places:
        sick[n * PAGE + off:n * PAGE + off + 8] = made.randbytes(8)
    return bytes(sick), bytes(well) + made.randbytes(PAGE), places       # the last page is for a mark


def inside(machine, command, wait=20):
    """What a shell in the machine says, or None."""
    try:
        ran = subprocess.run([VX, 'machine', 'exec', machine, '--', 'sh', '-c', command], capture_output=True, stdin=subprocess.DEVNULL, timeout=wait)
    except subprocess.TimeoutExpired:
        return None
    return ran.stdout if ran.returncode == 0 else None


class Case:
    """The sick machine as a point, and the 64 words that cure it."""

    def __init__(self):
        sick, well, places = rows()
        self.sick_row, self.well_row, self.tail = sick, well[:PAGE * PAGES], well[-PAGE + 32:]
        machine = make(NAME + 'first')
        points = []
        try:
            with tempfile.TemporaryDirectory() as folder:
                for name, data in (('sick.row', sick), ('well.row', well), ('watch.pl', WATCHER.encode())):
                    with open(f'{folder}/{name}', 'wb') as file:
                        file.write(data)
                    vx('machine', 'fs', 'write', machine, '/srv/' + name, '--input', f'{folder}/{name}')
            inside(machine, 'cp /srv/well.row /dev/shm/row')
            points.append(capture(machine, NAME + 'well'))
            inside(machine, 'dd if=/srv/sick.row of=/dev/shm/row bs=4096 conv=notrunc 2>/dev/null')
            points += pair(machine, NAME + 'pair')
            h, s = memory_of(points[0], NAME + 'memory'), memory_of(points[2], NAME + 'memory')
            pages = [at for at in range(0, len(s), PAGE) if s[at:at + PAGE] != h[at:at + PAGE]]
            self.at = []
            for n, off in places:
                own = [at for at in pages if s[at:at + PAGE] == sick[n * PAGE:(n + 1) * PAGE] and h[at:at + PAGE] == well[n * PAGE:(n + 1) * PAGE]]
                if len(own) != 1:
                    raise Failed(f'page {n} of the row is at {len(own)} places')
                self.at.append(own[0] + off)
            self.words = [(at, number(s, at), number(h, at)) for at in self.at]
            self.words.append(self.envoys_word(machine, points[1], points[2]))
            for n in range(LATER):
                tool(machine, 'set', f'later{n}', f'new{n}')
            inside(machine, 'setsid perl /srv/watch.pl >/dev/null 2>&1 </dev/null &')
            time.sleep(1)
            self.programs, self.began = tool(machine, 'ids'), start_id(machine)
            self.point = capture(machine, NAME + 'now')
        finally:
            clean(NAME + 'first')
            for point in points:
                vx('point', 'remove', point)
        say('the machine is ready; its 64 words begin with', *self.words[0], 'and end with', *self.words[-1])

    def envoys_word(self, machine, healthy, sick):
        """Envoy's own count, found by the search as it would be for anybody."""
        from find import Runner, find
        command = [sys.executable, os.path.join(TOP, 'mixed', 'virtax_runner.py')]
        with tempfile.TemporaryDirectory(dir='/var/tmp') as folder:
            two = ['--healthy', healthy, '--sick', sick, '--cache', folder, '--name', NAME + 'search']
            subprocess.run([*command, 'pair', *two, '--case', 'envoy', '--out', f'{folder}/pair.json'], check=True)
            with open(f'{folder}/pair.json') as file:
                asked = json.load(file)
            runner = Runner([*command, 'run', *two, '--health', os.path.join(TOP, 'envoy', 'health_envoy.py'), '--limit', '5'])
            try:
                found = find(asked, runner, say)
            finally:
                runner.end()
        if found['verdict'] != 'found' or len(found['words']) != 1:
            raise Failed(f'the search for the word of Envoy ended with {found}')
        word = found['words'][0]
        return word['at'], word['sick'], word['healthy']

    def order(self):
        return [f'{at}:{old}:{new}' for at, old, new in self.words]


def number(memory, at):
    return f'{int.from_bytes(memory[at:at + 8], "little"):016x}'


class Patient:
    """One fresh copy of the sick machine, which is now the running machine, and the monitor that runs it."""

    def __init__(self, case, name):
        self.case, self.name = case, NAME + name + '-'
        self.copy = Copy(case.point, self.name)
        if not self.copy.running:
            raise Failed(f'the machine did not start: {self.copy.why}')
        self.id = self.copy.id
        # Its monitor: the one that gives its machine the page in which a text just written inside is found.
        mark = os.urandom(16).hex()
        inside(self.id, f'printf {mark} | dd of=/dev/shm/row bs=4096 seek={PAGES} conv=notrunc 2>/dev/null')
        self.monitor, self.memory = self.find(mark)

    def find(self, mark):
        row = self.case.words[0][0] // PAGE * PAGE
        for pid in map(int, subprocess.run(['pgrep', '-x', 'virtax-vmm'], capture_output=True, text=True).stdout.split()):
            with open(f'/proc/{pid}/maps') as maps:
                start = min((int(line.split('-')[0], 16) for line in maps if 'virtax-memory' in line and ' 00000000 ' in line), default=None)
            if start is None:
                continue
            with open(f'/proc/{pid}/mem', 'rb') as memory:
                memory.seek(start + row)
                if memory.read(PAGE)[-8:] != self.case.sick_row[PAGE - 8:PAGE]:
                    continue
                if not hasattr(self.case, 'mark_at'):
                    memory.seek(start)
                    whole = memory.read(512 << 20)
                    places = [found.start() for found in re.finditer(mark.encode(), whole) if found.start() % PAGE == 0 and whole[found.start() + 32:found.start() + PAGE] == self.case.tail]
                    if len(places) != 1:
                        raise Failed(f'the mark is at {len(places)} places')
                    self.case.mark_at = places[0]
                memory.seek(start + self.case.mark_at)
                if memory.read(32) == mark.encode():
                    return pid, start
        raise Failed('no monitor holds the machine')

    def words(self):
        """The 64 words as the monitor's memory holds them, or None when the monitor is gone."""
        try:
            with open(f'/proc/{self.monitor}/mem', 'rb') as memory:
                held = []
                for at, _, _ in self.case.words:
                    memory.seek(self.memory + at)
                    held.append(f'{struct.unpack("<Q", memory.read(8))[0]:016x}')
                return held
        except OSError:
            return None

    def state(self):
        """old, new, or how many of the 64 words are old, new and neither. Envoy's count moves for a moment while a
        connection is checked, so an unclear answer is asked again."""
        def ask():
            held = self.words()
            if not held:
                return 'gone'
            old = sum(word[1] == now for word, now in zip(self.case.words, held))
            new = sum(word[2] == now for word, now in zip(self.case.words, held))
            return 'old' if old == 64 else 'new' if new == 64 else f'mixed: {old} old, {new} new, {64 - old - new} neither'
        said = waited(lambda: (now := ask()) in ('old', 'new', 'gone') and now, 2)
        return said or ask()

    def seen_inside(self):
        """The 63 words of the row as a program in the machine reads them."""
        row = inside(self.id, f'head -c {PAGE * PAGES} /dev/shm/row')
        return 'no answer' if row is None else 'old' if row == self.case.sick_row else 'new' if row == self.case.well_row else 'mixed'

    def later(self):
        """How many of the values stored after the healthy point Redis still has. Asked past Envoy, which may be sick."""
        said = inside(self.id, f'for n in $(seq 0 {LATER - 1}); do redis-cli get later$n; done') or b''
        return sum(one == f'new{n}' for n, one in enumerate(said.decode().split()))

    def looks(self):
        said = (inside(self.id, 'cat /dev/shm/seen') or b'').split()
        return {'looks': int(said[0]), 'mixed': int(said[1])} if len(said) == 2 else None

    def all(self):
        """Everything asked after a cut."""
        try:
            phase = vx('machine', 'get', self.id)['phase']
        except Failed as failed:
            phase = str(failed)[-80:]
        if inside(self.id, 'true', 10) is None:
            return {'memory': self.state(), 'phase': phase, 'health': 'no answer'}
        before = self.looks()
        seen = {'memory': self.state(), 'seen_inside': self.seen_inside(), 'phase': phase, 'health': health(self.id)[0],
                'old_connection': tool(self.id, 'held', 'PING'), 'later_values': self.later(),
                'same_programs': tool(self.id, 'ids') == self.case.programs, 'same_start': start_id(self.id) == self.case.began}
        after = self.looks()
        return {**seen, 'watcher': after, 'watcher_goes_on': bool(before and after and after['looks'] > before['looks'])}

    def end(self):
        clean(self.name)


# ---- what is there, and what is left ----

def there():
    """The machines, disks, points and mix files on this server."""
    found = {f'{what} {one["id"]}': one.get('name') or '' for what in ('machine', 'disk', 'point') for one in vx(what, 'list')[what + 's']}
    return {**found, **{f'file {name}': name for name in os.listdir(DIRECTORY)}}


def left(before, undo):
    """What is there and was not before, by kind, and whether the undo file is."""
    count = {}
    for one in set(there()) - set(before):
        kind = one.split()[0]
        count[kind] = count.get(kind, 0) + 1
    return {**count, **({'undo file': 1} if os.path.exists(undo) else {})}


def main_pid(service):
    return int(subprocess.run(['systemctl', 'show', '-p', 'MainPID', '--value', service], capture_output=True, text=True).stdout)


def back(machine):
    """Waits until control and worker answer for the machine again, or for a while. Gives the seconds."""
    since = time.monotonic()
    good = waited(lambda: answers('machine', 'list') and (inside(machine, 'echo yes', 5) or b'').strip() == b'yes', 60)
    return round(time.monotonic() - since, 1) if good else None


def answers(*order):
    try:
        vx(*order, wait=5)
        return True
    except Failed:
        return False


def calm():
    """systemd waits longer each time a service was killed. That is for a service that fails by itself."""
    subprocess.run(['systemctl', 'reset-failed', 'virtax-worker', 'virtax-control'], capture_output=True)


def again(ask, done, times=12):
    """Asks the same heal again until it says it is done, as somebody would who was cut off."""
    for turn in range(1, times + 1):
        code, said = ask()
        if done(code, said):
            return {'asks': turn, 'said': said[-400:]}
        time.sleep(2)
    return {'asks': times, 'said': said[-400:], 'never': True}


# ---- one `vx machine heal`, cut at every step ----

def address(program, parts):
    """Where in the program's file the one function is whose name holds all of `parts`."""
    with open(PROGRAMS[program], 'rb') as file:
        data = file.read()
    sections, = struct.unpack_from('<Q', data, 0x28)
    count, = struct.unpack_from('<H', data, 0x3c)
    table = [struct.unpack_from('<IIQQQQIIQQ', data, sections + 64 * n) for n in range(count)]
    found = []
    for section in table:
        if section[1] == 2:
            names = table[section[6]][4]
            for at in range(section[4], section[4] + section[5], 24):
                name, kind, _, _, value, _ = struct.unpack_from('<IBBHQQ', data, at)
                if kind & 15 == 2:
                    text = data[names + name:data.index(b'\0', names + name)].decode()
                    if text.startswith('_RNv') and all(part in text for part in parts):
                        found.append(value)
    if len(found) != 1:
        raise Failed(f'{len(found)} functions of {program} hold {parts}')
    return found[0]


def steps(words):
    """Every step of an order of `words` words, in order: its name, the program that is held there, and where."""
    code = {name: (program, ('code', address(program, parts))) for name, (program, parts) in CODE.items()}
    names = list(code)
    found = [('vx has made the undo file', 'vx', ('call', 'fsync'))]
    found += [(name, *code[name]) for name in names[:4]]
    found += [(f'{n + 1} of {len(words)} compared', 'monitor', ('read', at)) for n, (at, _, _) in enumerate(words)]
    found += [(f'{n + 1} of {len(words)} written', 'monitor', ('write', at)) for n, (at, _, _) in enumerate(words)]
    return found + [(name, *code[name]) for name in names[4:]]


def order(case, victim, options):
    """One order of 64 words for each step; `victim` is killed there."""
    chosen = steps(case.words)
    done = []
    for n, (step, program, stop) in enumerate(chosen):
        if options.only and not re.search(options.only, step):
            continue
        for _ in range(3):
            try:
                found = cut_order(case, victim, n, step, program, stop)
                break
            except Failed as failed:
                found = {'step': step, 'victim': victim, 'reached': False, 'why': str(failed)}
                say('once more:', failed)
                back_up()
        done.append(found)
        short = found.get('after', {})
        say(f'{victim} killed: {step}: memory {short.get("memory")}, {short.get("phase")}, {short.get("health")}, again {found.get("again", {}).get("asks")}, left {found.get("left")}')
    return done


def back_up():
    calm()
    for service in ('virtax-control', 'virtax-worker'):
        subprocess.run(['systemctl', 'start', service], capture_output=True)
    waited(lambda: answers('machine', 'list'), 60)
    clean(NAME)
    time.sleep(1)


def cut_order(case, victim, n, step, program, stop):
    patient = Patient(case, f'{victim}-{n}')
    try:
        with tempfile.TemporaryDirectory() as folder:
            before, undo = there(), f'{folder}/undo.json'
            command = [VX, '--json', 'machine', 'heal', patient.id, *case.order()]
            pids = {'control': main_pid('virtax-control'), 'worker': main_pid('virtax-worker'), 'monitor': patient.monitor}
            plan = {'program': os.path.basename(PROGRAMS[program]), 'stop': stop, 'told': f'{folder}/told', 'said': f'{folder}/said', 'monitor': patient.monitor,
                    'memory': patient.memory, 'places': [at for at, _, _ in case.words], 'start': [*command, '--undo', undo] if program == 'vx' else None}
            asking = None
            if program != 'vx' and victim == 'vx':     # it waits for the answer while another program is held
                asking = subprocess.Popen(['sh', '-c', f'kill -STOP $$; exec "$@" >{plan["said"]} 2>&1', 'vx', *command, '--undo', undo])
                pids['vx'] = asking.pid
            plan['victim'] = 'self' if victim == program else pids.get(victim, 'self')
            with open(f'{folder}/plan', 'w') as file:
                json.dump(plan, file)
            attach = [] if program == 'vx' else ['-p', str(pids[program])]
            holder = subprocess.Popen(['gdb', '-n', '-batch', '-x', os.path.join(HERE, 'hold.py'), *attach], env={**os.environ, 'CUT_PLAN': f'{folder}/plan'},
                                      stdin=subprocess.DEVNULL, stdout=open(f'{folder}/gdb', 'w'), stderr=subprocess.STDOUT)
            try:
                if not waited(lambda: os.path.exists(plan['told'] + '.ready') or holder.poll() is not None, 30) or not os.path.exists(plan['told'] + '.ready'):
                    with open(f'{folder}/gdb') as file:
                        raise Failed(f'gdb did not get ready: {file.read()[-500:]}')
                if program != 'vx' and asking is None:
                    asking = subprocess.Popen([*command, '--undo', undo], stdout=open(plan['said'], 'w'), stderr=subprocess.STDOUT)
                elif asking:
                    os.kill(asking.pid, 18)            # SIGCONT: now it asks
                holder.wait(40)
                if asking:
                    asking.wait(45)
            except subprocess.TimeoutExpired:
                raise Failed(f'the step "{step}" was not reached in time') from None
            finally:
                for one in (holder, asking):
                    if one and one.poll() is None:
                        one.kill()
            if not os.path.exists(plan['told']):
                with open(f'{folder}/gdb') as file:
                    raise Failed(f'gdb said nothing: {file.read()[-500:]}')
            with open(plan['told']) as file:
                told = json.load(file)
            if not told['reached'] or not told.get('killed'):
                raise Failed(f'the step "{step}" was not reached: {told}')
            with open(plan['said'], errors='replace') as file:
                said = file.read().strip()[-400:]
            away = back(patient.id) if victim != 'monitor' else waited(lambda: vx('machine', 'get', patient.id)['phase'] == 'stopped', 15) and None
            at_cut = [sum(word[1] == now for word, now in zip(case.words, told['words'])), sum(word[2] == now for word, now in zip(case.words, told['words']))]
            found = {'step': step, 'victim': victim, 'held': program, 'reached': True, 'old_at_the_cut': at_cut[0], 'new_at_the_cut': at_cut[1],
                     'vx_said': said, 'seconds_until_it_answers': away, 'after': patient.all(), 'left': left(before, undo)}

            def ask():
                ran = subprocess.run(command, capture_output=True, text=True, timeout=45)
                return ran.returncode, (ran.stdout + ran.stderr).strip()
            if victim == 'monitor':                     # its machine is gone with it: there is nothing to heal any more
                found['again'] = {'code': ask()[0], 'said': ask()[1][-400:]}
            else:
                found['again'] = again(ask, lambda code, _: code == 0)
                found['in_the_end'] = patient.all()
                found['left_in_the_end'] = left(before, undo)
            return found
    finally:
        calm()
        patient.end()


# ---- the whole of safe_heal, cut at every call of vx ----

def chain(case, victim, options):
    plain = cut_chain(case, victim, 0)
    calls = plain['calls']
    say(f'nothing cut: {len(calls)} calls of vx, healed {plain["after"]["memory"]}, left {plain["left"]}')
    done = [plain]
    chosen = [n for n in range(1, len(calls) + 1) if not options.only or re.search(options.only, calls[n - 1])]

    def one(n):
        for _ in range(3):
            try:
                found = cut_chain(case, victim, n)
                break
            except Failed as failed:
                found = {'step': calls[n - 1], 'call': n, 'victim': victim, 'reached': False, 'why': str(failed)}
                say('once more:', failed)
                if victim in ('control', 'worker'):
                    back_up()
        short = found.get('after', {})
        say(f'{victim} killed at call {n}, {found["step"]}: memory {short.get("memory")}, {short.get("phase")}, {short.get("health")}, '
            f'left {found.get("left")}, again {found.get("again", {}).get("asks")}, left then {found.get("left_in_the_end")}')
        return found
    return done + [one(n) for n in chosen]      # one after the other: what is left behind must be of this one


def cut_chain(case, victim, n):
    patient = Patient(case, f'{victim}-{n}')
    try:
        with tempfile.TemporaryDirectory() as folder:
            undo = f'{folder}/undo.json'
            with open(f'{folder}/order.json', 'w') as file:
                json.dump({'machine': patient.id, 'words': [{'at': at, 'expect': old, 'write': new} for at, old, new in case.words]}, file)
            with open(f'{folder}/certificate.json', 'w') as file:
                json.dump({'verdict': 'found', 'words': [{'at': at, 'sick': old, 'healthy': new} for at, old, new in case.words]}, file)
            check = ['--health', os.path.join(TOP, 'envoy', 'health_envoy.py'), '--undo', undo]
            if victim == 'splinter':
                command = [os.path.join(TOP, 'splinter'), 'heal', patient.id, '--certificate', f'{folder}/certificate.json', *check]
            else:
                command = [sys.executable, os.path.join(TOP, 'heal', 'safe_heal.py'), patient.id, '--words', f'{folder}/order.json', *check]
            pid = {'control': lambda: main_pid('virtax-control'), 'worker': lambda: main_pid('virtax-worker'), 'monitor': lambda: patient.monitor}.get(victim, lambda: 0)()
            cutting = {**os.environ, 'PATH': os.path.join(HERE, 'between') + ':' + os.environ['PATH'], 'CUT_DIR': folder, 'CUT_AT': str(n), 'CUT_WHO': victim,
                       'CUT_PID': str(pid), 'CUT_VX': VX}
            open(f'{folder}/calls', 'w').close()
            ran = subprocess.Popen(command, env=cutting, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            # A killed program may leave children that go on with their own work: they hold this pipe until they end.
            try:
                said = ran.communicate(timeout=150)[0]
            except subprocess.TimeoutExpired:
                ran.kill()
                raise Failed(f'safe_heal did not end at call {n}') from None
            with open(f'{folder}/busy', 'a') as busy:
                fcntl.flock(busy, fcntl.LOCK_EX)
            if n and not os.path.exists(f'{folder}/cut'):
                raise Failed(f'call {n} did not come')
            with open(f'{folder}/calls') as file:
                calls = [plain(line) for line in file]
            away = back(patient.id) if victim != 'monitor' else None
            found = {'step': calls[n - 1] if n else 'nothing is cut', 'call': n, 'victim': victim, 'reached': True, 'said': said[-600:], 'ended_with': ran.returncode,
                     'seconds_until_it_answers': away, 'after': patient.all(), 'left': ours(undo)}
            if not n:
                return {**found, 'calls': calls}

            def ask():
                one = subprocess.run(command, capture_output=True, text=True, timeout=200)
                return one.returncode, (one.stdout + one.stderr).strip()
            if victim == 'monitor':
                code, last = ask()
                found['again'] = {'code': code, 'said': last[-400:]}
            else:
                found['again'] = again(ask, lambda code, _: code == 0, 3)
            found['in_the_end'] = patient.all()
            found['left_in_the_end'] = ours(undo)
            return found
    finally:
        calm()
        tidy(patient)
        patient.end()


def plain(line):
    """A call of vx without the names that are new each time."""
    line = re.sub(r'^--json ', '', line.strip())
    line = re.sub(r'\b(mch|machine|dsk|disk|pnt|point|snp|img)_[0-9a-zA-Z]+', lambda found: found[1], line)
    line = re.sub(r'( \d+:[0-9a-f]{16}:[0-9a-f]{16})+', ' 64 words', line)
    return re.sub(r'splinter-heal-\d+-', '', re.sub(r'/tmp/\S+/', '', line))[:120]


def ours(undo):
    """What safe_heal made and nobody removed."""
    count = {}
    for one, name in there().items():
        if name.startswith('splinter-heal-'):
            kind = one.split()[0]
            count[kind] = count.get(kind, 0) + 1
    return {**count, **({'undo file': 1} if os.path.exists(undo) else {})}


def tidy(patient):
    """After a case, what safe_heal left is removed by the test, so that the next case does not see it."""
    for _ in range(3):
        try:
            clean('splinter-heal-')
            for point in vx('point', 'list')['points']:
                if (point.get('name') or '').startswith('splinter-heal-'):
                    vx('point', 'remove', point['id'])
            remove_lost_files()
            return
        except Failed as failed:
            say(failed)
            time.sleep(3)


# ---- heals made wrong on purpose ----

def poke(patient, at, new):
    """Writes past virtax into the memory of the running machine: no pause and no compare."""
    with open(f'/proc/{patient.monitor}/mem', 'r+b', buffering=0) as memory:
        memory.seek(patient.memory + at)
        memory.write(struct.pack('<Q', int(new, 16)))


def broken(case, _, options):
    """Three wrong heals and the real one, asked the same questions. The test is good only when it sees the difference."""
    done = []

    def kept(patient, way):
        """The machine changes one word itself just before the heal. Is its value still there after it?"""
        at, _, _ = case.words[10]
        poke(patient, at, 'c0ffee00c0ffee00')     # stands for the machine's own write, at the worst moment
        way(patient, 64)
        return patient.words()[10] == 'c0ffee00c0ffee00'

    def real(patient, until):
        subprocess.run([VX, 'machine', 'heal', patient.id, *case.order()], capture_output=True, timeout=45)

    def one_by_one(patient, until):
        for word in case.order()[:until]:
            subprocess.run([VX, 'machine', 'heal', patient.id, word], capture_output=True, timeout=45)

    def no_pause(patient, until):
        for at, _, new in case.words[:until]:
            poke(patient, at, new)
            time.sleep(0.002)

    for name, way in (('the real heal', real), ('one order for each word', one_by_one), ('written from outside: no pause, no compare', no_pause)):
        for until in (1, 32, 63, 64):
            if way is real and until != 64:
                continue
            patient = Patient(case, f'broken-{len(done)}')
            try:
                before = patient.looks()
                way(patient, until)
                time.sleep(0.5)
                after = patient.looks()
                done.append({'heal': name, 'cut_after_words': until, 'memory': patient.state(), 'seen_inside': patient.seen_inside(),
                             'mixed_looks_of_the_watcher': after['mixed'] - before['mixed'], 'looks': after['looks'] - before['looks']})
            finally:
                patient.end()
            say(done[-1])
        patient = Patient(case, f'broken-{len(done)}')
        try:
            done.append({'heal': name, 'the_machine_changed_a_word_first': True, 'its_value_is_kept': kept(patient, way), 'memory': patient.state()})
        finally:
            patient.end()
        say(done[-1])
    return done


def already(case, _, options):
    """An order that would change nothing, with a value that the machine does not hold. vx should say so."""
    patient = Patient(case, 'already')
    try:
        at, old, new = case.words[0]
        done = []
        for what, value in (('the value the machine holds', old), ('a value it does not hold', new)):
            ran = subprocess.run([VX, '--json', 'machine', 'heal', patient.id, f'{at}:{value}:{value}'], capture_output=True, text=True, timeout=45)
            done.append({'asked': what, 'code': ran.returncode, 'said': (ran.stdout + ran.stderr).strip()})
            say(done[-1])
        return done
    finally:
        patient.end()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('what', choices=['order', 'chain', 'broken', 'already'])
    parser.add_argument('victim', nargs='?', default='')
    parser.add_argument('--only', help='only the steps whose name matches this')
    parser.add_argument('--out', required=True)
    options = parser.parse_args()
    case = None
    try:
        case = Case()
        done = {'order': order, 'chain': chain, 'broken': broken, 'already': already}[options.what](case, options.victim, options)
        with open(options.out, 'w') as file:
            json.dump({'what': options.what, 'victim': options.victim, 'words': [{'at': at, 'old': old, 'new': new} for at, old, new in case.words],
                       'seconds': round(time.monotonic() - began), 'cases': done}, file, indent=1)
        say(f'{len(done)} cases written to {options.out}')
        return 0
    finally:
        clean(NAME)
        if case:
            vx('point', 'remove', case.point)


if __name__ == '__main__':
    sys.exit(main())
