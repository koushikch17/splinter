"""Runs inside gdb. It stops one program at one exact place, kills another program (or the same one) there, and lets go.

What to do comes as JSON in the file named by CUT_PLAN; what happened goes to the file its "told" names."""
import json
import os
import signal
import struct
import time

import gdb

with open(os.environ['CUT_PLAN']) as file:
    plan = json.load(file)


def base(pid, program):
    """Where the program's file begins in the memory of the process."""
    with open(f'/proc/{pid}/maps') as maps:
        return min(int(line.split('-')[0], 16) for line in maps if line.rstrip().endswith('/' + program))


def gone(pid):
    try:
        with open(f'/proc/{pid}/stat') as file:
            return file.read().rsplit(')', 1)[1].split()[0] in 'ZX'
    except (FileNotFoundError, ProcessLookupError):
        return True


def words():
    """The ordered words as they are at this moment, read past the monitor from the memory it gives its machine."""
    try:
        with open(f'/proc/{plan["monitor"]}/mem', 'rb') as memory:
            held = []
            for at in plan['places']:
                memory.seek(plan['memory'] + at)
                held.append(f'{struct.unpack("<Q", memory.read(8))[0]:016x}')
            return held
    except OSError:
        return []


for line in ('set pagination off', 'set confirm off', 'handle all nostop noprint pass', 'set breakpoint pending off'):
    gdb.execute(line, to_string=True)
if plan['start']:
    gdb.execute('file ' + plan['start'][0], to_string=True)
    gdb.execute('set args ' + ' '.join(plan['start'][1:]) + f' > {plan["said"]} 2>&1', to_string=True)
    gdb.execute('starti', to_string=True)
held = gdb.selected_inferior().pid
kind, where = plan['stop']
if kind == 'code':
    gdb.execute(f'break *{base(held, plan["program"]) + where}', to_string=True)
elif kind == 'read':
    gdb.execute(f'rwatch *(unsigned long long *){plan["memory"] + where}', to_string=True)
elif kind == 'write':
    gdb.execute(f'watch *(unsigned long long *){plan["memory"] + where}', to_string=True)
else:
    gdb.execute(f'catch syscall {where}', to_string=True)
with open(plan['told'] + '.ready', 'w') as file:
    file.write(str(held))

seen = []
gdb.events.stop.connect(lambda event: seen.append(isinstance(event, gdb.BreakpointEvent)))
gdb.execute('continue', to_string=True)
if kind == 'call' and seen and seen[-1]:
    gdb.execute('continue', to_string=True)      # once when the call begins, once when it has ended
there = bool(seen) and seen[-1]
told = {'reached': there, 'held': held, 'words': words() if there else []}
if there:
    gdb.execute('delete', to_string=True)
    victim = held if plan['victim'] == 'self' else plan['victim']
    os.kill(victim, signal.SIGKILL)
    until = time.monotonic() + 10
    while victim != held and not gone(victim) and time.monotonic() < until:
        time.sleep(0.005)
    told['killed'] = victim == held or gone(victim)
with open(plan['told'], 'w') as file:
    json.dump(told, file)
if there and plan['victim'] != 'self' and not plan['start']:
    gdb.execute('detach', to_string=True)
elif gdb.selected_inferior().pid:
    gdb.execute('continue', to_string=True)      # to its end
