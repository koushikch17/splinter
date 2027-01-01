### Words that only cure together

Some cures need several words in different places, and none of them cures alone. When no single place cures, the search looks for these (`search/together.py`):

1. It remembers which words were harmless: a group with them stayed sick and killed nothing.
2. It puts a large share of those words into one machine, other words each time. Of sets like these, about half are survived. All words at once always killed the machine.
3. When such a set cures, it leaves out part after part for as long as the rest still cures (delta debugging, after Zeller). A set that kills says nothing about the cure, so its part stays.
4. What killed a set is tried again beside a larger one. The last third of the machines is kept for this.

The proof afterwards is the same as for one word.

`search/test_two_words.py` plants a fault in two files of one machine. Both words must be right again. On new GitHub servers:

| | |
|---|---|
| Two words | found, proved both ways and healed in 4 of 5 runs, with 463 to 549 machines in 4 to 8 minutes. The fifth did not end within 40 minutes |
| Three words | found, proved and healed in 1 of 4 runs, with 2855 machines in 32 minutes. The other three did not end within 40 minutes |
| Two easy faults | found with 72 to 78 machines, 73 and 74 in round 5 |
| Envoy | every check good in 4 of 4 runs, the word found with 90 to 99 machines |

The search changed between these runs. With the search as it is now, two words were found in 2 of 2 runs and three words in 1 of 2.

Not solved: `redis-stopped`. The search gave up after 2000 machines, twice. A stopped program sleeps in another place inside Linux than one that waits for a client. We took the healthy words of that place by hand, knowing where to look: with the thread's record and its stack, the program stayed asleep. With the list that wakes it as well, the machine hung, 4 of 4 times on each of 5 servers. So we know of no set of healthy words that cures it, and did not show that there is none.

Known limits:

- Each further word makes it less likely that one set holds them all. Three words often take longer than 40 minutes.
- A cure that works only now and then is still taken, and then refused by the proof. That is what happens with `save-failed-once`.
