"""Tests how the faults are drawn, without a machine: python3 memcached/test_draws.py"""
import itertools
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from memcached_machine import PROGRAM, changed, draws, writable

LISTED = [(f'v{n}', 0x1000 + 64 * n, size) for n, size in enumerate([1, 4, 8, 7, 40, 64] * 20)]


def first(seed, part, count=200):
    return list(itertools.islice(draws(LISTED, seed, part, 8), count))


class Draws(unittest.TestCase):
    def test_a_seed_always_draws_the_same(self):
        self.assertEqual(first('a', 3), first('a', 3))
        self.assertNotEqual(first('a', 3), first('b', 3))

    def test_servers_share_no_variable_and_leave_none_out(self):
        seen = [{one[0][0] for one in first('a', part)} for part in range(1, 9)]
        self.assertEqual(sum(map(len, seen)), len(LISTED))
        self.assertEqual(len(set.union(*seen)), len(LISTED))

    def test_a_fault_stays_in_its_variable(self):
        for (_, _, size), offset, length, _ in first('a', 1, 2000):
            self.assertTrue(0 <= offset and 1 <= length <= 4 and offset + length <= size)

    def test_changes(self):
        old = bytes.fromhex('05000000')
        self.assertEqual(changed(old, ('zero', 7)).hex(), '00000000')
        self.assertEqual(changed(old, ('one', 7)).hex(), '01000000')
        self.assertEqual(changed(old, ('all ones', 7)).hex(), 'ffffffff')
        self.assertEqual(changed(old, ('one bit', 33)).hex(), '07000000')
        self.assertEqual(changed(old, ('any', 0x01020304)).hex(), '04030201')
        self.assertEqual(changed(b'\x01', ('any', 0x01020304)).hex(), '04')

    def test_only_its_own_writable_memory(self):
        maps = [(0x1000, 0x2000, 'r-xp', 0, PROGRAM), (0x2000, 0x3000, 'r--p', 0x1000, PROGRAM), (0x3000, 0x4000, 'rw-p', 0x2000, PROGRAM),
                (0x4000, 0x6000, 'rw-p', 0, ''), (0x7000, 0x8000, 'rw-p', 0, '[heap]'), (0x9000, 0xa000, 'rw-p', 0, '')]
        self.assertEqual(writable(maps), [(0x3000, 0x4000), (0x4000, 0x6000)])


if __name__ == '__main__':
    unittest.main()
