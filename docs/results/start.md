# One command to start

**Only for a server made for this.** `setup/try.sh` makes a user of its own (`splinter-try`, who may use sudo without a password), installs virtax, and runs our code in the kernel. `--remove` takes virtax out of the server, with every machine on it.

Not green yet. The first run ([53275596367](https://github.com/koushikch17/splinter/actions/runs/53275596367)): servers that cannot do it were refused and not changed. On two servers the demo went through, also after it had been killed half way, and then `--remove` failed on both. It ended at the first step that had nothing to do, and did not say so.

The second run ([53276669904](https://github.com/koushikch17/splinter/actions/runs/53276669904)) is red too. The demo went through again on both servers and `--remove` came to its end in 7 seconds, but the search after it found files: the dumps that Linux had made of the machines that the demo ends (they hold the memory of those machines), and a folder in `/tmp` of virtax's installer, which we had killed. `--remove` takes both out now. This has not run yet.

## For the README

```bash
sudo setup/check.sh             # only looks: KVM, Linux, Secure Boot, memory, disk. Changes nothing
sudo setup/try.sh               # installs virtax 0.1.30 as it is released, and shows both harms without Splinter and with it
sudo setup/try.sh --remove      # takes all of it out again. ENDS every machine on this server
```

Without a server: fork the repository, open Actions, choose "try" and press "Run workflow".

## What it does not show

- The bad code is planted and the failed page is simulated.
- It was tried on GitHub's servers only. Secure Boot was not switched on: the script was shown a Linux that says so.
- The button works only once `try.yml` is on the default branch of the repository or the fork. We have not pressed it.
- `--remove` leaves the packages that Ubuntu added, and names them.
- It also leaves the lines in the server's own logs, and dumps of virtax's monitor from before `setup/try.sh` came.
- virtax has no command that takes it out. `--remove` follows what its installer says to take off a host, for release 0.1.30.
