#!/usr/bin/env python3
"""What proof/large.py does around the machines, tested without one. usage: python3 proof/test_large.py"""
import os
import subprocess
import tempfile
import unittest
from unittest import mock

import large
from splinter_mix import Failed

BASH = os.environ.get('BASH_PROGRAM', 'bash')
FOUND = {'verdict': 'found', 'words': [{'at': 8, 'sick': 'f' * 16, 'healthy': '0' * 16}], 'trials': 9, 'void': 1, 'proof': {}}


class Sizes(unittest.TestCase):
    def test_sizes(self):
        self.assertEqual([large.sizes(memory) for memory in (512, 2048, 4096, 8192)], [(0, 0), (1536, 16), (3584, 32), (7168, 64)])
        self.assertEqual(large.sizes(2048, 5), (1536, 5))
        self.assertEqual(large.sizes(512, 5), (0, 0))

    def test_changed_values_are_different_and_from_everywhere(self):
        chosen = large.spread(1536, 16)
        self.assertEqual((len(set(chosen)), chosen[0], chosen[-1]), (16, 0, 1440))
        self.assertEqual(large.spread(0, 0), [])


class Fits(unittest.TestCase):
    def test_what_fits(self):
        github = dict(give=15983, free=14154, processors=4)
        self.assertEqual([large.copies_at_once(memory, memory // 128, **github) for memory in (512, 1024, 2048, 4096, 8192)], [2, 2, 2, 1, 0])
        self.assertEqual(large.copies_at_once(8192, 64, 25088, 30000, 8), 1)
        self.assertEqual(large.copies_at_once(8192, 64, 25087, 30000, 8), 0)
        self.assertEqual(large.copies_at_once(8192, 64, 90000, 19583, 8), 0)      # virtax may give it, but it is not free
        self.assertEqual(large.copies_at_once(2048, 16, 1 << 40, 30000, 8), 4)

    def test_what_virtax_may_give(self):
        node = {'kind': 'worker', 'memoryTotal': 1000 * large.MIB, 'memoryGiven': 300 * large.MIB}
        for nodes, may in (({**node, 'overcommit': 1}, 700), ({**node, 'overcommit': 2.0}, 1700), ({**node, 'overcommit': 'disabled'}, 1 << 40),
                           (node, 700), ({'kind': 'control'}, 900)):
            with mock.patch.object(large, 'vx', lambda *_: {'nodes': [{'kind': 'control'}, nodes]}):
                self.assertEqual(large.may_give(900), may)


class Files(unittest.TestCase):
    def test_a_sparse_copy_is_the_same(self):
        for data in (b'', b'\0' * 3 * large.MIB, os.urandom(9) + b'\0' * 3 * large.MIB + b'x', b'\0' * large.MIB + b'y' + b'\0' * 2 * large.MIB):
            with tempfile.TemporaryDirectory() as folder:
                with open(f'{folder}/one', 'wb') as file:
                    file.write(data)
                large.sparse(f'{folder}/one', f'{folder}/other')
                with open(f'{folder}/other', 'rb') as file:
                    self.assertTrue(file.read() == data)

    def test_last_json(self):
        self.assertEqual(large.last_json('a\n{"n": 1}\n{"n": 2}\nb\n'), {'n': 2})
        self.assertEqual(large.last_json('nothing'), {})


class Scripts(unittest.TestCase):
    """The scripts that run in the machine, with a redis-cli that says what it was given."""

    def ran(self, script, answer, *words):
        return subprocess.run([BASH, '-c', f'redis-cli() {{ {answer}; }}\n{script}', 'bash', *words],
                              capture_output=True, text=True, check=True).stdout.strip()

    def test_write(self):
        for order, answer in (('set fill:$n', 'OK'), ('setrange fill:$n 0', str(large.VALUE))):
            good = f'got=$(wc -c); [ $got = {large.VALUE} ] && [ "$3" = fill:7 ] && echo {answer}'
            self.assertEqual(self.ran(large.WRITE.replace('ORDER', order), good, '7 7'), '2')
            self.assertEqual(self.ran(large.WRITE.replace('ORDER', order), good, '7 8'), '1')

    def test_digest_reads_each_value_once(self):
        whole = self.ran(large.DIGEST, 'echo "$2"', '3', '5')
        self.assertEqual(whole, self.ran('printf "fill:3\\nfill:4\\n" | sha256sum', ':'))


class Flow(unittest.TestCase):
    """The order of the steps, and what the last line says when one of them fails."""

    def run_test(self, certificate=FOUND, heals=({'healed': True, 'held_us': 1500},), after='healthy'):
        options = mock.Mock(memory=2048, change=None, parallel=2, most=10, minutes=1)
        test, heals, state = large.Test(options), list(heals), ['healthy']
        removed, room = [], mock.Mock()

        def answer(*_, **__):
            done = heals.pop(0)
            state[0] = after if done.get('healed') else 'sick'
            return mock.Mock(stdout=large.json.dumps(done), returncode=0 if done.get('healed') else 1)

        def vx(*words, **_):
            removed.append(words) if words[1] == 'remove' else None
            return {'id': words[-1]}

        def keep(point, name, target):
            with open(target, 'wb') as file:
                file.write(name[-1].encode() * 4096)
            return 1.0
        fakes = {
            'server': lambda *_: {'copies_at_once': 2}, 'Room': lambda _: room, 'make': lambda *_, **__: 'mac', 'write': mock.Mock(), 'vx': vx, 'keep': keep, 'on_disk': os.path.getsize,
            'end': lambda machine: removed.append(machine), 'digest': lambda *_: ['same'], 'inside': lambda *_, **__: 'MemAvailable: 204800 kB',
            'trigger': lambda _: state.__setitem__(0, 'sick'), 'health': lambda _: (state[0], ''),
            'tool': lambda _, *words: {'get': words[-1].replace('later', 'new') if 'later' in words[-1] else 'kept', 'held': '+PONG'}.get(words[0], ''),
            'Timed': lambda *_: mock.Mock(times=(5, 7, 9)), 'find': lambda *_: certificate,
        }
        slow = mock.patch.object(large.Test, 'slow_heal', lambda *_: large.json.loads(answer().stdout))
        disk = mock.patch.object(large.shutil, 'disk_usage', lambda _: mock.Mock(free=0))
        alarm = mock.patch.multiple(large.signal, create=True, alarm=mock.Mock(), signal=mock.Mock())
        make_folder = tempfile.mkdtemp
        place = mock.patch.object(large.tempfile, 'mkdtemp', lambda *given, **named: self.folder if named else make_folder(*given))
        with mock.patch.multiple(large, **fakes), mock.patch.object(large.subprocess, 'run', answer), \
                mock.patch.object(large.time, 'sleep', lambda _: None), place, slow, disk, alarm:
            os.makedirs(self.folder, exist_ok=True)
            try:
                test.run()
            except Failed as failed:
                test.seen.update(stopped=test.step, why=str(failed))
        room.back.assert_called_once_with()      # also after a failure
        self.assertIn('mac', removed)
        self.assertEqual(sum(word[:2] == ('point', 'remove') for word in removed), 2)
        self.assertFalse(os.path.exists(self.folder))
        return test.seen

    def setUp(self):
        outer = tempfile.TemporaryDirectory()
        self.addCleanup(outer.cleanup)
        self.folder = os.path.join(outer.name, 'large')

    def test_all_good(self):
        seen = self.run_test()
        self.assertEqual((seen['found'], seen['healed'], seen['healed_with_waits'], seen['held_ms'], seen['machine_ms'], seen['words']), (True, True, 'as they are in splinter heal', 1.5, 7, 512))
        self.assertNotIn('stopped', seen)

    def test_longer_waits_are_told(self):
        seen = self.run_test(heals=({'healed': False, 'why': 'the copy did not start'}, {'healed': True}))
        self.assertEqual((seen['healed'], seen['healed_with_waits'][:6], seen['why_not_as_it_is']), (True, 'longer', 'the copy did not start'))

    def test_failures_are_told(self):
        seen = self.run_test(certificate={**FOUND, 'verdict': 'not-found', 'words': []})
        self.assertEqual((seen['found'], seen['healed'], seen['stopped']), (False, False, 'search and proof'))
        seen = self.run_test(heals=({'healed': False, 'why': 'a'}, {'healed': False, 'why': 'b'}))
        self.assertEqual((seen['found'], seen['healed'], seen['stopped'], seen['why']), (True, False, 'heal', 'not healed: b'))
        seen = self.run_test(after='sick')
        self.assertEqual((seen['healed'], seen['stopped']), (False, 'after the heal'))


if __name__ == '__main__':
    unittest.main()
