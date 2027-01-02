# One command to start

Not run yet. This page gets its numbers and the link of the run when it is green.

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
- The button is there only when `try.yml` is on the main branch of the fork.
- `--remove` leaves the packages that Ubuntu added, and names them.
- virtax has no command that takes it out. `--remove` follows what its installer says to take off a host, for release 0.1.30.
