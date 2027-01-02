# QEMU runner

Answers the search's questions with real Envoy machines in QEMU, so the search can be built and tested without a virtax server.

It needs the QEMU test kit (`lib.py`, `cases.py`, `setup.sh`, `t0.py`, `mk.py`), which is not in this repository. So this folder is a record: its results can be read, but not made again from here.

1. Run the kit's `setup.sh` with sudo, then in `/tmp/g3`: `python3 t0.py && G3_WORKERS=2 python3 mk.py ev`.
   If it stops with "Permission denied: System.map", run `sudo chmod a+r /boot/System.map-6.8.0-163-generic`.
2. Copy `qemu_runner.py` and `test_qemu_runner.py` into `/tmp/g3`.
3. `python3 qemu_runner.py pair --case ev --out pair.json` writes which pages and words differ.
4. `python3 qemu_runner.py run --case ev --parallel 2` answers questions, one JSON object a line.

| Ask | Answer |
|---|---|
| `{"id":7,"base":"sick","take":[[4104,8]]}` | `{"id":7,"outcome":"healthy","why":"","ms":310}` |
| `{"id":8,"values":[4104]}` | `{"id":8,"values":[{"at":4104,"sick":"ffffffffffffffff","healthy":"0000000000000000"}]}` |

`outcome` is `healthy`, `sick` or `void`. Void means the machine crashed, hung or lost a program: it is never counted as sick. A wrong question is void too, and `why` starts with "bad question".

Each machine at a time needs about 0.5 GB of memory, and the snapshots 1.4 GB. The addresses change each time `mk.py` runs, so make `pair.json` again after it.

Test: `python3 test_qemu_runner.py ADDRESS`, with the address the kit's `s3.py` wrote to `found-ev.json`.

## Results

`results/` has the logs of one search for Envoy issue 50320 (Envoy 1.40.0, 448 MB machine, QEMU without KVM): 382 pages and 16737 words differ, and one word was found. Put into the sick machine it cured 8 of 8; the sick word broke the healthy machine 8 of 8; other words cured 0 of 8.
