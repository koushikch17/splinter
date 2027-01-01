"""Works out a lost page from the private copies that machines made of it, and from its checksum. Nothing else is known.

Where all copies say the same, that is taken. Where they differ, each word is one of the values that the copies have,
and the checksum says which ones belong together. More than one answer, or none: it is refused."""
import ctypes
import os
import struct
import subprocess
import tempfile

PAGE = 4096
DOUBTS = 12           # words in doubt that are still tried
MOST = 1 << 16        # ways to choose them. A wrong one fits the checksum once in 4 billion


def built():
    folder = tempfile.mkdtemp()
    source = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pages.c')
    subprocess.run(['cc', '-O2', '-msse4.2', '-shared', '-fPIC', '-o', f'{folder}/pages.so', source], check=True)
    return ctypes.CDLL(f'{folder}/pages.so')


library = built()
library.sum_of.restype = ctypes.c_uint32


def sum_of(page):
    return library.sum_of(page, ctypes.c_long(len(page)))


def one_word(at, value):
    """What this word alone adds to a page's checksum."""
    return sum_of(struct.pack('<Q', value) + bytes(PAGE - at * 8 - 8))


def rebuilt(copies, wanted):
    """(page, how) with how 'same' (a copy is the page) or 'worked out', or (None, why)."""
    for copy in copies:
        if sum_of(copy) == wanted:
            return copy, 'same'
    words = [struct.unpack('<512Q', copy) for copy in copies]
    first, doubts, ways = words[0], [], 1
    for at, values in enumerate(zip(*words)):
        others = set(values) - {values[0]}
        if others:
            doubts.append((at, sorted(others)))
            ways *= len(others) + 1
            if len(doubts) > DOUBTS or ways > MOST:
                return None, 'too many doubts'
    if not doubts:
        return None, 'all copies changed alike'
    sums = [(sum_of(copies[0]), ())]
    for at, others in doubts:
        choices = [(0, None)] + [(one_word(at, value ^ first[at]), (at, value)) for value in others]
        sums = [(total ^ more, (*chosen, choice)) for total, chosen in sums for more, choice in choices]
    fitting = [chosen for total, chosen in sums if total == wanted]
    if len(fitting) != 1:
        return None, 'no choice fits' if not fitting else 'several fit'
    page = list(first)
    for choice in filter(None, fitting[0]):
        page[choice[0]] = choice[1]
    return struct.pack('<512Q', *page), 'worked out'
