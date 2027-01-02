"""One client of Envoy whose connection is opened once and never again. Every answer must be one more than the last."""
import json
import os
import subprocess
import sys
import threading
import time

sys.path.insert(1, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'envoy'))

# In the machine: one connection through Envoy to Redis. It never opens a second one, and ends when that one is dead.
ASK = r'''exec 3<>/dev/tcp/127.0.0.1/11001 || exit 3
while IFS= read -r number; do
  printf 'INCR client\r\n' >&3 || exit 4
  IFS= read -r -t 120 line <&3 || exit 5
  echo "$number ${line%$'\r'}"
done'''


class Client(threading.Thread):
    """Asks, waits for the answer, rests 10 ms and asks again. The clock is the server's, so a machine that stands still is seen."""
    def __init__(self, machine, rest=0.01):
        super().__init__(daemon=True)
        self.rest, self.stop, self.phase, self.answers, self.wrong = rest, False, 'start', 0, ''
        self.gaps, self.longest = {}, {}      # by phase: how many gaps, and the longest in ms
        self.asks = subprocess.Popen(['vx', 'machine', 'exec', machine, '--input', '--', 'bash', '-c', ASK],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        self.start()

    def run(self):
        last = time.monotonic()
        try:
            while not self.stop:
                phase = self.phase
                self.asks.stdin.write(f'{self.answers + 1}\n')
                said = self.asks.stdout.readline().strip()
                now = time.monotonic()
                if said != f'{self.answers + 1} :{self.answers + 1}':
                    self.wrong = f'after {self.answers} answers: {said!r}, the command {self.asks.poll()}'
                    return
                self.answers += 1
                gap, last = (now - last) * 1000, now
                for where in {phase, self.phase}:      # one that began in a phase and ended in the next counts for both
                    self.gaps[where] = self.gaps.get(where, 0) + 1
                    self.longest[where] = max(self.longest.get(where, 0), gap)
                time.sleep(self.rest)
        except OSError as error:
            self.wrong = f'after {self.answers} answers: {error}'

    def ended(self):
        self.stop = True
        self.join(130)
        self.asks.stdin.close()
        self.asks.terminate()
        return not self.wrong and not self.is_alive()

    def told(self):
        return json.dumps({phase: [self.gaps[phase], round(self.longest[phase], 1)] for phase in self.gaps})
