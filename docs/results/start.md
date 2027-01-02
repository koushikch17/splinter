# One command to start

**Only for a server made for this.** `setup/try.sh` makes a user of its own (`splinter-try`, who may use sudo without a password), installs virtax, and runs our code in the kernel. `--remove` takes virtax out of the server, with all that is in it. It refuses when a machine or a point is there that the demo does not name; `--remove --all` does not look and deletes them too.

Run five times on new GitHub servers with 4 processors, three servers in each of the first four runs and four in the fifth. The first two runs are red, the last three are green:

| Run | Servers that cannot do it | The demo | `--remove` |
|---|---|---|---|
| [53275596367](https://github.com/koushikch17/splinter/actions/runs/53275596367) | refused, not changed | as expected, 3 of 3 times | **failed** on 2 of 2 servers: it ended at the first step that had nothing to do, and did not say so |
| [53276669904](https://github.com/koushikch17/splinter/actions/runs/53276669904) | refused, not changed | as expected, 3 of 3 times | came to its end, but **left files** on 2 of 2 servers: Linux's dumps of the machines that the demo ends, and on one a folder in `/tmp` of virtax's installer, which we had killed |
| [53277761970](https://github.com/koushikch17/splinter/actions/runs/53277761970) | refused, not changed | as expected, 3 of 3 times | **nothing left** on 2 of 2 servers |
| [53283810565](https://github.com/koushikch17/splinter/actions/runs/53283810565), with both kinds of sudo | refused, not changed | as expected, 3 of 3 times | **nothing left** on 2 of 2 servers |
| [53288585224](https://github.com/koushikch17/splinter/actions/runs/53288585224), with the repairs told of below | refused, not changed | as expected, 4 of 4 times | **nothing left** on 3 of 3 servers |

| In the first two green runs | 53277761970 | 53283810565, sudo-rs 0.2.13 | 53283810565, sudo 1.9.17p2 |
|---|---|---|---|
| `setup/try.sh` on a new server, with the installation of virtax | 3 min 0 s | 3 min 44 s | 3 min 34 s |
| `setup/try.sh` the second time | 1 min 14 s | not tried | 1 min 33 s |
| `setup/try.sh --remove` | 5 s | 8 s | 7 s |

- **With Splinter 0 of 5 machines got a wrong byte, each of the 10 times in the three green runs.** Without the check it was 2, 2, 4, 3, 3, 3, 5, 2, 2 and 3 of 5. With the repair 5 of 5 machines went on, without it 5 of 5 ended.
- A plain Ubuntu 26.04 has sudo-rs as its sudo, and it can have the older one too. The whole way went through with each of them.
- In run 53277761970 `setup/try.sh` was killed on one server with `kill -9` during the installation, and again while the demo was attached. The third start went through, in 2 min 6 s. Run 53283810565 left this test out.
- A tester read the script after these runs and found three faults. Started again on a server with a machine of one's own and Splinter attached, it refused and said that nothing was done, but had taken Splinter off before. And killed in its first moment it left a folder that `--remove` did not see. Started again, it also removed every restore point whose name begins with `demo-`, whoever had made it. All three are repaired: a start removes no points, it looks at everything that can make it refuse before it changes anything, and a start does not take off a Splinter that somebody else attached, but for the first case below. They were then tried on new servers:
  - Run [53288585224](https://github.com/koushikch17/splinter/actions/runs/53288585224): killed during the installation and again while the demo was attached, the third start went through in 1 min 24 s. It left the restore point of the killed demo where it was and named it, and the new demo made one of the same name beside it. `--remove` then took all out, and nothing was left. On two other servers the whole way went through with sudo-rs in 3 min 12 s, and with the older sudo in 3 min 25 s.
  - [`proof/edges/edges.sh`](../../proof/edges/edges.sh) does what the tester described, on a real server. Its first run [53286874149](https://github.com/koushikch17/splinter/actions/runs/53286874149) was red: it showed the first two faults, one of `attach --watch` ([there](watch.md)), and had a mistake of its own. After the repairs all of it was as it should be, run [53287967565](https://github.com/koushikch17/splinter/actions/runs/53287967565). Run [53290123378](https://github.com/koushikch17/splinter/actions/runs/53290123378) did it once more with `setup/try.sh` as it is now, and is green too. There a machine of one's own was on the server: a new start and `--remove` both refused with 3 and named it, and it was still there. **Not tried on a server:** somebody else's restore point, a machine with exactly a name of the demo, a virtax that does not answer, and `--remove --all`.
- **Two limits with a Splinter that you attached yourself.** When a demo was killed and its machines are still there, the next start takes your attach for the demo's and takes it off. And `--remove` takes Splinter off whoever attached it, as it takes out all of virtax.
- Refused were: no KVM, a Linux that takes signed modules only, a start without root, Debian in a container, and a server with somebody else's virtax. For the first three, files, packages and modules were compared before and after: the same, line for line.
- "Nothing left" is a search for virtax's and our names in files, kernel modules, users, network, services, processes and packages.

## The commands

```bash
sudo setup/check.sh             # only looks: KVM, Linux, Secure Boot, memory, disk. Changes nothing
sudo setup/try.sh               # installs virtax 0.1.30 as it is released, and shows both harms without Splinter and with it
sudo setup/try.sh --remove      # takes all of it out again. Refuses when a machine or a point of yours is in virtax
```

Without a server: fork the repository, open Actions, choose "try" and press "Run workflow".

## What it does not show

- The bad code is planted and the failed page is simulated.
- It was tried on GitHub's servers only. The first three runs did not print which sudo they used. Secure Boot was not switched on: the script was shown a Linux that says so.
- The button works only once `try.yml` is on the default branch of the repository or the fork. We have not pressed it.
- `--remove` leaves the packages that Ubuntu added, and names them.
- `--remove` knows the demo's machines and points by their exact names (`demo-code`, `demo-page` and their copies `-0` to `-3`): one of yours with exactly such a name is deleted with them. After a killed demo the next start, too, deletes a machine of yours with such a name, but no points. `--remove` does not look at disks that belong to no machine, and it takes Splinter off whoever attached it.
- It also leaves the lines in the server's own logs, and dumps of virtax's monitor from before `setup/try.sh` came.
- virtax has no command that takes it out. `--remove` follows what its installer says to take off a host, for release 0.1.30.
