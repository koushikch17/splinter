"""The health check for the machine of the test, which prints a text from its memory again and again.

A health file has one function, check(copy, limit). `copy` is the running machine (copy.id is its
id, copy.lines() what its program has written) and `limit` the seconds it may take. It returns
('healthy' or 'sick' or 'void', why). Say 'void' whenever the answer is not clear."""
import re
import time

TEXT = re.compile(r'FLAG[0-9a-f]{16}\.{4}(A{8}|B{8})')


def check(copy, limit):
    until = time.monotonic() + limit
    before = None
    while (left := until - time.monotonic()) > 0:
        lines = copy.lines(wait=min(3, left))
        if before is None:
            before = len(lines) or None      # no lines at all: the log could not be read yet
        elif len(lines) >= before + 2:       # the first new line may still be from before the copy
            text = TEXT.fullmatch(lines[-1].strip())
            if not text:
                return 'void', f'it prints something else: {lines[-1][:60]!r}'
            return ('healthy' if text[1][0] == 'A' else 'sick'), ''
        time.sleep(0.05)
    return 'void', 'it prints nothing new'
