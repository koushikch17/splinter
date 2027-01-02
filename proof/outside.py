#!/usr/bin/env python3
"""A client outside the machine, in another network namespace of the same server, keeps its one TCP connection through a public port of
virtax while the machine is healed again and again.

usage: sudo python3 proof/outside.py world                     before virtax is installed
       proof/run.sh proof/outside.py [FOLDER] [--heals 6]      (virtax's programs must have our changes)

`world` makes a network namespace that stands for the world outside, behind a card of this server. The installers take the
card that leads to 1.1.1.1, so a route for that one address makes it virtax's card. A call to a public port then takes virtax's
whole way: the card, the ingress node, the worker, the machine's own card. There is no other Linux and no cable on that way.

The machine has Envoy in front of Redis, as in envoy/, and a public port. The client is a process of this server in that world.
It opens one connection and asks the next question 1 ms after each answer. An answer holds the question's number, Redis's own
count of the questions, and a mark. The mark in the machine goes up by one after each point that is taken of it, before any copy
of that point is started. So a copy only knows an older mark than the machine, and an older mark in an answer gives a copy away."""
import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path[1:1] = [os.path.join(ROOT, folder) for folder in ('module/first', 'mixed', 'envoy', 'heal')]

WORLD, CARD = 'outside', 'outside0'
HERE_AT, THERE_AT = '198.51.100.10', '198.51.100.1'      # addresses that are kept for examples: nobody has them
SCRIPT = "return {ARGV[1], redis.call('INCR', 'asked'), redis.call('GET', 'mark')}"
ASKS = 3            # how often a refused heal is asked for again
RESTARTED = 30      # seconds that a new Envoy may take to be there
TOTAL_RETRANS = 100      # where Linux's struct tcp_info has tcpi_total_retrans


def world():
    for command in (f'ip netns add {WORLD}', f'ip link add {CARD} type veth peer name wan netns {WORLD}',
                    f'ip address add {HERE_AT}/24 dev {CARD}', f'ip link set {CARD} up',
                    f'ip -n {WORLD} address add {THERE_AT}/24 dev wan', f'ip -n {WORLD} link set wan up', f'ip -n {WORLD} link set lo up',
                    f'ip route add 1.1.1.1/32 via {THERE_AT} dev {CARD} src {HERE_AT}'):
        subprocess.run(command.split(), check=True)
    print(subprocess.run(['ip', 'route', 'get', '1.1.1.1'], capture_output=True, text=True, check=True).stdout.strip())


# ---- the client, a process of its own ----

class Asker:
    def __init__(self, address, port):
        self.rest, self.phase, self.stop, self.say = 0.01, 'start', False, 0
        self.seen = {'answers': 0, 'missing': 0, 'twice': 0, 'miscounted': 0, 'older': 0, 'mark': 0, 'opened': 0, 'first': None, 'wrong': '', 'phases': {}}
        until = time.monotonic() + 30      # a new public port takes a moment to carry. A call that is not answered opens nothing
        while True:
            try:
                self.socket = socket.create_connection((address, port), timeout=3)
                break
            except OSError:
                if time.monotonic() > until:
                    raise
                time.sleep(0.5)
        self.seen['opened'] += 1       # the only place where a connection is made
        self.seen['from'] = self.socket.getsockname()[1]
        self.socket.settimeout(120)
        self.file = self.socket.makefile('rb')

    def orders(self):
        for line in sys.stdin:
            word, _, rest = line.strip().partition(' ')
            if word == 'phase':
                self.phase = rest
            elif word == 'rest':
                self.rest = float(rest)
            elif word == 'say':
                self.say += 1
        self.stop = True

    def line(self):
        line = self.file.readline()
        if not line.endswith(b'\r\n'):
            raise OSError('the connection was closed')
        return line[:-2].decode()

    def answer(self):
        """(the question's number, Redis's count, the mark)"""
        head = self.line()
        if head != '*3':
            raise ValueError(f'an answer that begins with {head!r}')
        self.line()
        number, count = int(self.line()), int(self.line()[1:])
        self.line()
        return number, count, int(self.line())

    def take(self, asked):
        """Reads until the answer to this question is there, and counts what is not as it should be."""
        seen = self.seen
        while True:
            number, count, mark = self.answer()
            seen['first'] = seen['first'] or [number, count, mark]
            seen['miscounted'] += count != number
            seen['older'] += mark < seen['mark']
            seen['mark'] = max(seen['mark'], mark)
            if number < asked:
                seen['twice'] += 1
                continue
            seen['missing'] += number - asked
            return

    def run(self):
        seen, said = self.seen, 0
        threading.Thread(target=self.orders, daemon=True).start()
        try:
            while not self.stop:
                phase, began = self.phase, time.monotonic()
                self.socket.sendall(f'EVAL "{SCRIPT}" 0 {seen["answers"] + 1}\r\n'.encode())
                self.take(seen['answers'] + 1)
                seen['answers'] += 1
                took = (time.monotonic() - began) * 1000
                for where in {phase, self.phase}:      # one that began in a phase and ended in the next counts for both
                    answers, longest = seen['phases'].get(where, (0, 0))
                    seen['phases'][where] = (answers + 1, round(max(longest, took), 1))
                if said < self.say:
                    said += 1
                    seen['sent_again'] = int.from_bytes(self.socket.getsockopt(socket.IPPROTO_TCP, socket.TCP_INFO, 256)[TOTAL_RETRANS:TOTAL_RETRANS + 4], 'little')
                    print(json.dumps(seen), flush=True)
                time.sleep(self.rest)
        except (OSError, ValueError) as error:
            seen['wrong'] = f'after {seen["answers"]} answers: {error}'
            print(json.dumps(seen), flush=True)


class Client:
    """The client as the test sees it."""
    def __init__(self, address, port):
        self.port, self.asks = port, subprocess.Popen(['ip', 'netns', 'exec', WORLD, sys.executable, os.path.abspath(__file__), 'ask', address, str(port)],
                                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)

    def order(self, *words):
        try:
            self.asks.stdin.write(' '.join(map(str, words)) + '\n')
        except OSError:      # it has ended, and what it saw is in its last line
            pass

    def says(self):
        """What it has seen so far. When its connection was lost it has said so in its last line, and ended."""
        self.order('say')
        line = self.asks.stdout.readline()
        return json.loads(line) if line else {'answers': 0, 'wrong': f'the client ended with {self.asks.wait()}'}

    def connections(self):
        """The client's ends of all connections to the port that Linux has in the world outside, also of closed ones."""
        with open(f'/proc/{self.asks.pid}/net/tcp') as file:
            ends = [line.split()[1:3] for line in file.readlines()[1:]]
        return [int(own.split(':')[1], 16) for own, other in ends if int(other.split(':')[1], 16) == self.port]

    def end(self):
        self.asks.kill()
        self.asks.wait()
        for pipe in (self.asks.stdin, self.asks.stdout):
            try:
                pipe.close()
            except OSError:      # an order that the client did not live to read
                pass


# ---- the test ----

class Machine:
    """Envoy's machine of envoy/, with a card on a network of virtax."""
    def __init__(self, network):
        import envoy_machine
        from splinter_mix import vx

        def with_card(*words, **more):
            if words[:2] == ('machine', 'create'):
                words = (*words[:3], '--net', f'eth0={network}', *words[3:])
            return vx(*words, **more)
        envoy_machine.vx = with_card
        try:
            self.id = envoy_machine.make('outside-machine')
        finally:
            envoy_machine.vx = vx
        self.tool, self.mark = envoy_machine.tool, 0
        self.next_mark()

    def next_mark(self):
        from splinter_mix import Failed
        self.mark += 1
        if self.tool(self.id, 'set', 'mark', str(self.mark)) != '+OK':
            raise Failed('the machine did not take a new mark')

    def capture(self, machine, name):
        """Takes the place of safe_heal's own `capture`: a point, and a new mark in the machine before a copy can be started."""
        from splinter_mix import capture
        point = capture(machine, name)
        if machine == self.id:
            self.next_mark()
        return point

    def health(self):
        from envoy_machine import health
        return health(self.id)[0]

    def envoy(self):
        """(Envoy's process id, when it began in ticks since the machine's Linux started), or None when none is seen."""
        from common import inside
        ids = (self.tool(self.id, 'ids') or '').split()
        if 'envoy' not in ids:
            return None
        number = ids[ids.index('envoy') + 1]
        return began(inside(self.id, f'cat /proc/{number}/stat'), number)

    def bug(self):
        """Two connections are counted, the one of machine/run and the client's. So three uncounted ones must go for the count to be below zero."""
        for words in (('limit', 'false'), ('visit',), ('visit',), ('visit',), ('limit', 'true')):
            self.tool(self.id, *words)
            time.sleep(0.5)
        return self.health() == 'sick'


def began(stat, number):
    """From what /proc/NUMBER/stat says: the 22nd field is the start. None when the process was gone."""
    return (int(number), int(stat.rsplit(')', 1)[1].split()[19])) if stat else None


def heal(machine, words, name, refused):
    """Splinter's heal with its rehearsal. A refused one is shown, counted and asked for again. True when the machine was healed."""
    import health_envoy
    import safe_heal
    safe_heal.capture = machine.capture
    for ask in range(1, ASKS + 1):
        with tempfile.TemporaryDirectory() as folder:
            options = safe_heal.options_of([machine.id, '--words', '-', '--health', '-', '--undo', f'{folder}/undo.json'])
            try:
                done = safe_heal.safe_heal(machine.id, words, health_envoy.check, options, f'{name}{ask}-')
            except safe_heal.Refused as why:
                refused.append(str(why))
                print(f'     refused, ask {ask}: {why}', flush=True)
                continue
        print(f'     healed at try {done["tries"]}, the machine was held for {done["held_us"] / 1000:.1f} ms', flush=True)
        return True
    return False


def main():
    from common import check, failures
    from splinter_mix import Failed, end, vx
    options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    options.add_argument('folder', nargs='?', help='not used: the other tests of the lists get one')
    options.add_argument('--heals', type=int, default=6)
    options = options.parse_args()
    if not os.path.exists(f'/run/netns/{WORLD}'):
        sys.exit('outside: there is no world outside. `proof/outside.py world` makes it, before virtax is installed')
    machine = client = network = None
    made = {'points': [], 'ports': []}
    try:
        network = vx('network', 'create', '--name', 'outside-network')['id']
        machine = Machine(network)
        port = vx('port', 'allocate', 'ports', 'tcp', '--to', f'{machine.id}:eth0:11001')
        made['ports'].append(port['id'])
        check('the public port is on the card of the world outside', port['address'] == HERE_AT, f'{port["address"]}:{port["port"]}')
        client = Client(port['address'], port['port'])
        test(machine, client, network, made, options.heals, check)
    except Failed as failed:
        check('virtax did what it was asked', False, failed)
    finally:
        if client:
            client.end()
        for one in made['ports']:
            vx('port', 'release', one)
        if machine:
            end(machine.id)
        for point in made['points']:
            vx('point', 'remove', point)
        if network:
            vx('network', 'remove', network)
    print(f'outside: {len(failures)} failed: {failures}' if failures else 'outside: all good', flush=True)
    return bool(failures)


def test(machine, client, network, made, heals, check):
    from splinter_mix import Copy, waited
    from test_quarantine import Watch
    first = client.says()
    check('a client outside is answered through the public port', first['answers'] and not first['wrong'], first['wrong'] or first['first'])
    if first['wrong']:
        return
    programs, watch = machine.tool(machine.id, 'ids'), Watch()

    client.order('phase', 'two points')
    made['points'].append(machine.capture(machine.id, 'outside-healthy'))
    sick = machine.bug()
    check('the bug came: nobody new is let in', sick)
    made['points'].append(machine.capture(machine.id, 'outside-sick'))
    client.order('phase', 'search')
    client.order('rest', 0.001)
    words, healed, refused = [], 0, []
    with tempfile.TemporaryDirectory() as folder:
        found = subprocess.run([sys.executable, os.path.join(ROOT, 'splinter'), 'find', *made['points'], '--health', os.path.join(ROOT, 'envoy', 'health_envoy.py'),
                                '--case', 'outside', '--out', f'{folder}/certificate.json', '--limit', '5']).returncode == 0
        if found:
            with open(f'{folder}/certificate.json') as file:
                words = [(word['at'], word['sick'], word['healthy']) for word in json.load(file)['words']]
    check('Splinter finds the word in the machine with a card', found, words)
    for number in range(1, heals + 1 if found else 0):
        client.order('phase', f'heal {number}')
        if number > 1 and not machine.bug():
            check(f'the bug came, time {number}', False, machine.health())
            break
        healed += heal(machine, words, f'splinter-heal-{os.getpid()}-{number}-', refused) and machine.health() == 'healthy'
        client.order('phase', 'between')
        time.sleep(1)
    copies = watch.end()

    seen, ends = client.says(), client.connections()
    once = not seen['wrong'] and seen['opened'] == 1 and ends == [seen['from']]
    print('     by phase, the answers and the longest wait in ms:', json.dumps(seen['phases']))
    print(f'     TCP segments the client sent again: {seen.get("sent_again")}; heals refused: {len(refused)} {refused}')
    print(f'outside client (another network namespace of the same server): {seen["answers"]} answers over one connection, {seen["missing"]} missing, {seen["twice"]} twice, '
          f'{"connection never opened again" if once else "THE CONNECTION WAS LOST: " + seen["wrong"]}, '
          f'longest wait {max(longest for _, longest in seen["phases"].values())} ms, {healed} heals in that time', flush=True)
    check('the running machine was healed each time, and 5 times or more', healed == heals >= 5, f'{healed} of {heals}')
    check('the client has the connection it opened first, and Linux knows of no other', once, ends)
    check('no answer is missing or came twice, and Redis counted each question once', seen['answers'] > 1000 and not seen['missing'] + seen['twice'] + seen['miscounted'],
          f'{seen["miscounted"]} counted wrong')
    check('every answer came from the machine: no mark was older than one before it, and the last is the newest', not seen['older'] and seen['mark'] == machine.mark,
          f'{seen["older"]} older, mark {seen["mark"]} of {machine.mark}')
    nets = [(card['network'], card['egress']) for its in copies.values() for card in its]
    check('every copy had one card, on an empty network of its own with no way out',
          copies and len({net for net, _ in nets}) == len(nets) == len(copies) and network not in dict(nets) and not any(out for _, out in nets), f'{len(copies)} copies seen')
    check('the programs in the machine are the same', machine.tool(machine.id, 'ids') == programs, programs)
    room = machine.tool(machine.id, 'room')
    check('the count is exact: with two connected, 48 more are let in and no 49th', room == '48', room)

    # Controls: would this test have noticed?
    with Copy(made['points'][0], 'outside-reached', net=network) as copy:
        port = vx_port(copy.id, made)
        other = Client(port['address'], port['port'])
        said = other.says()
        other.end()
        check('control: a copy that can be reached answers with an older mark and a wrong count', said['first'] and said['first'][2] < machine.mark and said['miscounted'],
              said['first'] or said['wrong'])
    # `tool restart` ends at the first answer, and that can still be one of the old Envoy on its way out. So we wait for one that began later.
    before, old = client.says(), machine.envoy()      # the connection must still be there, or losing it would show nothing
    machine.tool(machine.id, 'restart')

    def newer():
        now = machine.envoy()
        return now if now and old and now[1] > old[1] else None
    new, said = waited(newer, RESTARTED), client.says()
    check('control: when Envoy is started again, the client loses the connection it had until then', not before['wrong'] and new and said['wrong'].startswith('after '),
          f'{said["wrong"] or "THE CONNECTION IS STILL THERE"}; Envoy (process, start) {old}, then {new or f"none that began later in {RESTARTED} s"}')


def vx_port(machine, made):
    from splinter_mix import vx
    port = vx('port', 'allocate', 'ports', 'tcp', '--to', f'{machine}:eth0:11001')
    made['ports'].append(port['id'])
    return port


if __name__ == '__main__':
    if sys.argv[1:] == ['world']:
        world()
    elif sys.argv[1:2] == ['ask']:
        Asker(sys.argv[2], int(sys.argv[3])).run()
    else:
        sys.exit(main())
