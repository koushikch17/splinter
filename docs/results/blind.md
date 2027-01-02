# Faults drawn by a seed, in a program the search was never run on

Every fault in [docs/bugs.md](../bugs.md) was known to us while the order of the search was made. This test asks what the same search does with a program it never saw, and with faults that nobody chose. **State: the sealed run has not been made yet.**

## The protocol

Written before the run, and not changed after the seal.

1. The program is memcached 1.6.45 from its own image. `splinter find` is not run on it before the sealed run. `search/`, `mixed/`, `faults/`, `heal/` and `splinter` are those of main.
2. The health check (`memcached/machine/tool check`) is strict. Four new clients at once must get the exact answers to 15 orders each: store, read, count, delete, a value that has expired, a value of 5,000 bytes, one that is too large, and one stored at the start. A client connected since the start must be served. Then more clients come until one is refused, so a limit that is switched off is not healthy.
3. A smoke run shows that this check calls a healthy machine healthy, and that it notices a memcached that refuses clients, lost its values, has no limit, is stopped or is gone. It also draws one fault with the seed `smoke` and plants it. Nothing is searched there.
4. The seed is the first 8 hex digits of the hash of the commit that is sealed. So nobody chose it. The next commit only puts it into `proof/lists/top1-blind`.
5. A fault is one number of at most 4 bytes in one of memcached's own variables, overwritten while it runs. The seed shuffles all variables of its symbol table that it can write, and gives each of 8 servers other ones. Each draw takes a place in the variable and a change: 0, 1, all ones, one bit, or any number.
6. The first draw that keeps a copy sick at each of 7 looks in 30 seconds, with memcached still running, is the fault of that server. Draws stop after 10 minutes.
7. The machine is captured healthy, the fault is planted in it, and a second later it is captured sick. `splinter find` gets the two points and the health check, with the options of `faults/try_fault.py`. It is not told what was written or where. It is stopped after 30 minutes.
8. What is found and proved is healed in the running machine with `splinter heal`. It counts as healed when 10 checks in a row are healthy and memcached was not restarted.
9. There is one run with 8 servers, one fault each. Every result is written here, also when all 8 fail. Only a crash of the test itself may be repaired, and that is said here.

## What it cannot show

- The faults are planted, not bugs. They say nothing about how often such faults happen.
- Each fault begins as one wrong number, so a cure of one word is likely to exist. Real faults may need more.
- The healthy point is taken right before the fault. An older one differs in more words.
- The draw picks among variables, not among the bytes of the heap or of Linux.
- We read the list of memcached's variables while we wrote the draw, and the smoke run shows some draws of another seed.
- It is one program, on servers that are virtual machines themselves.

## Result

None yet.
