#!/usr/bin/env python3
"""Shows where Redis's threads stand inside Linux, in a healthy and in a stopped machine. It changes nothing."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for folder in ('../mixed', '../faults'):
    sys.path.insert(0, os.path.join(HERE, folder))
from fault_machine import inside, make, pair
from splinter_mix import Copy, differing, end, memory_of, vx

ASK = '''uname -r; cat /proc/sys/kernel/kptr_restrict
for t in /proc/$(/srv/tool redis)/task/*; do echo "== $(<$t/comm) $(cut -d' ' -f3 <$t/stat) wchan $(<$t/wchan) syscall $(<$t/syscall)"; cat $t/stack; done
grep -cE ' (do_signal_stop|ep_poll|init_task|__schedule)$' /proc/kallsyms; grep -E ' (do_signal_stop|ep_poll|init_task|__schedule|_text)$' /proc/kallsyms'''
NAMES = (b'redis-server', b'bio_close_file', b'bio_aof', b'bio_lazy_free', b'jemalloc_bg_thd')


def main():
    machine, points = make('words-look'), []
    try:
        points += pair(machine, 'redis-stopped', 'words-look')
        for point in points:
            with Copy(point, 'words-look-copy') as copy:
                print('-----', 'healthy' if point == points[0] else 'sick', '\n', inside(copy.id, ASK), flush=True)
        h, s = (memory_of(point, 'words-look-memory') for point in points)
        pages = differing(h, s)
        print(len(pages), 'pages differ')
        for name in NAMES:
            at = -1
            while (at := s.find(name + b'\0', at + 1)) >= 0:
                if at % 8 or h[at:at + 16] != s[at:at + 16]:
                    continue
                near = [word for page in range(at // 4096 - 1, at // 4096 + 2) for word in pages.get(page * 4096, []) if -3200 <= word - at < 2400]
                print(f'{name.decode()} at {at:#x}: {len(near)} words differ near it')
                for word in near:
                    print(f'   {word - at:+6d}  healthy {int.from_bytes(h[word:word + 8], "little"):016x}  sick {int.from_bytes(s[word:word + 8], "little"):016x}')
    finally:
        end(machine)
        for point in points:
            vx('point', 'remove', point)


if __name__ == '__main__':
    sys.exit(main())
