# Splinter

Team V's entry for the virtax holiday hackathon.

Splinter finds the few bytes in memory that keep a machine broken, checks them both ways, and repairs the machine while it runs. It works from two snapshots of the machine: one from when it was healthy, and one from now.

1. **Mix.** Start a copy of the sick machine with some of its memory from the healthy one.
2. **Search.** Try smaller and smaller pieces until only the bytes that matter are left.
3. **Check both ways.** The healthy bytes must cure the sick machine, and the sick bytes must break the healthy one.
4. **Heal.** Pause the running machine for a moment, compare and write those bytes, and let it go on.

This repairs the machine's state. It does not fix the bug that caused it.

