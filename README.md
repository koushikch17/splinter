# Splinter

Team V's entry for the virtax holiday hackathon.

Splinter finds the few bytes in memory that keep a machine broken, checks them both ways, and repairs the machine while it runs. It works from two snapshots of the machine: one from when it was healthy, and one from now.

1. **Mix.** Start a copy of the sick machine with some of its memory from the healthy one.
2. **Search.** Try smaller and smaller pieces until only the bytes that matter are left.
3. **Check both ways.** The healthy bytes must cure the sick machine, and the sick bytes must break the healthy one.
4. **Heal.** Pause the running machine for a moment, compare and write those bytes, and let it go on.

This repairs the machine's state. It does not fix the bug that caused it.

## What works now

| Part | State |
|---|---|
| Mixed machines on virtax | Works, tested on a real virtax |
| Compare-and-write in memory | Written, unit tests pass |
| `vx machine heal`, from the command to the running machine | Works, tested on a real virtax |
| Envoy issue 50320 in QEMU | Found and checked both ways |
| Search on virtax, practice run on a copy | Not done yet |

## Files

| Path | What |
|---|---|
| `virtax/COMMIT` | The virtax commit our changes go on |
| `virtax/patches/` | Our changes to virtax, in order, each with its tests |
| `setup/` | Builds virtax with the changes and installs it on one server |
| `mixed/` | Starts mixed machines, and tests them |
| `heal/` | Tests the `Heal` order on a running machine |
| `qemu/` | The same questions answered with QEMU, and its results |

## Run it

You need an x86-64 server with Ubuntu 24.04, `/dev/kvm`, a kernel of 6.17 or later (`linux-generic-hwe-24.04`), 16 GB of memory, 60 GB of free disk and passwordless sudo. The first build took 13 minutes on 8 processors.

```bash
setup/build.sh
setup/install.sh
. ~/splinter.env
sudo -E env PATH=$PATH python3 mixed/test_mixed.py
```

`setup/install.sh` changes the server: it installs virtax as system services and stops the machines that run on it. Use a server you can spare.

## Mixed machines

virtax starts a machine from a point (a snapshot with memory) on a copy of the point's disk. Before the machine is made, `mixed/splinter_mix.py` writes a file named by that disk to `/run/virtax/mix`. The monitor reads it and puts the bytes in before any processor runs. A file that cannot be followed whole stops the start.

`mixed/test_mixed.py` plants one value, saves the machine with it and without it, and swaps it. Result on our server ([log](mixed/results/planted-value.txt)):

| Machine | Result |
|---|---|
| Healthy, nothing put in | healthy 8 of 8 |
| Sick, nothing put in | sick 8 of 8 |
| Sick with the healthy word | healthy 8 of 8 |
| Healthy with the sick word | sick 8 of 8 |
| Sick with one other word | never cured, 0 of 8 |

24 mixed machines started and ended in 7.6 seconds, 8 at once. Our server is itself a virtual machine inside another one, so these times are not a benchmark.

Known limits:

- Putting in every page that differs is not a safe check. With one pair of points the machine ran 4 of 4 times, with another it hung 4 of 4 times. The processors and devices still have the state of the other point, which may be why.
- A single wrong word can leave a machine that never answers. Such a machine counts as void, not as sick.

## Heal

`vx machine heal` is a new command. It goes through a control node and the machine's worker to the monitor that runs the machine, and needs a valid API key like every other command:

```bash
vx machine heal MACHINE 0x1b8d2720:ffffffffffffffff:0000000000000000 --undo undo.json
vx machine heal MACHINE --words undo.json     # takes it back
```

It takes up to 64 words, each with its address, the value it should hold now and the value to write. The monitor pauses the machine, compares every word, and writes all of them or none. Then the machine goes on. The answer names the words that differed, or gives the words that undo the heal.

`heal/test_heal.py` sends it to a running machine that writes to its disk all the time. It needs `protobuf-compiler`, `python3-protobuf` and `python3-grpcio`:

```bash
sudo -E env PATH=$PATH python3 heal/test_heal.py
```

Result on our server ([log](heal/results/running-machine.txt)):

- The sick machine was healed while it ran, made sick again with the undo, and healed again.
- 200 heals in a row held the machine for 1.6 ms each at the median and 6.9 ms at the longest.
- No restart, no missed count, and every check of the disk was good.
- An order with one wrong value, a bad address or more than 64 words changed nothing.
- A point captured after the heal holds the healed value, and a machine started from it runs healed.
- With the storage server stopped, the heal was done, the lost disk was named and the machine stayed paused. When storage came back, virtax let it run again.

A machine that is moving to another server is refused. That case, and clusters of more than one server, are not tested.

## Licenses

The files in `virtax/patches` change virtax and stay under virtax's own licenses.
