# Limits

What Splinter does not do, and what we did not test.

**Everything**

- Nothing ran on bare metal. All our servers were virtual machines themselves.
- Clusters of more than one server are not tested.
- x86-64 only. Attach was tried with virtax 0.1.30 on Ubuntu 26.04.

**Attach and new code** ([all of them](../module/attach/README.md#what-it-cannot-do), [and of the check](../module/live/README.md#what-it-cannot-do))

- Our module is not signed. A server with Secure Boot refuses it.
- The server must be able to build modules: virtax's source, a compiler and the headers of its Linux. A module that we cannot build again exactly is refused.
- It lasts until `detach` or until the server starts again. It does not bring a server to another virtax release for good. Detach before you update virtax.
- The trial of attach lasts about ten seconds. If no machine asks for a page in that time, nothing is compared and our code is kept all the same. Attach says so.
- The module still has the switches of our tests. Root can use them to turn the check off or to spoil memory.
- It replaces code, not records. New code whose records differ is refused.
- The check looks at the pages that machines ask for. A page that a machine already owns is not compared when it writes there, as nothing else holds what must be in it. So code that spoils such a page is not seen, nor is everything else that bad code can do. Code that was wrong once in 100,000 faults was kept 6 of 12 times ([53197645969](https://github.com/koushikch17/splinter/actions/runs/53197645969)).
- Going back brings the old code back. What bad code wrote elsewhere stays. After the trial the old code does not come back by itself.
- Code that hangs or crashes takes the machine with it that met it. When it crashes while it holds the module's one big lock, every machine on the server stops. Our fixed part does not open that lock, because what it guards may be half changed. And any crash in the kernel may harm Linux itself. After code that hangs, or that crashes once its trial is over, our module cannot be taken out before the server starts again.
- Another live patch that replaces all others takes ours off. Attach is refused while another one is there.
- Giving back is not instant. Linux waits until each task has left our code.

**Failed memory**

- The failures are simulated: Linux is told that a page failed, and the page is overwritten or made unreadable. No chip was broken, and no processor reported a real memory error.
- Only memory that machines share is covered. Memory that one machine wrote for itself is not.
- A new layer has no spares for about a second. `status` counts the layers without.
- Spares take at most a sixteenth of the server's memory, for all machines together. One guest with an unusual memory pattern can use them up for all others.
- When a shared page broke and nobody noticed, the first machine that writes to it ends, although a spare exists. The others then get it back.
- A page under more than 256 machines is not repaired. Nor are two lost pages of one group of 16.
- A processor that cannot copy a broken page safely gets no repair, and attach is then refused.

**A stuck program**

- A machine with a network card is copied with its card, but each copy is alone on an empty network. So the health check must not need a neighbour. What virtax offers on the host itself, such as its name server, still hears the copies. Tried with a planted word on 3 servers ([53231541417](https://github.com/koushikch17/splinter/actions/runs/53231541417)).
- It needs our patches in virtax, and a point from when the machine was healthy, of the same start of its Linux.
- A machine that is moving to another server is refused.
- A heal is taken back when the machine is not healthy after it. It is not taken back if one of its words has changed since, or if virtax does not answer. Then the command fails and keeps the undo file, and `vx machine heal MACHINE --words undo.json` tries again. While a word differs, that changes nothing and names the value it found. What is left is to search again, or to restart the program. We have no test for a word that changes after the heal.
- Taking back changes those words and nothing else. What the program did in between stays. Take a point before the heal if you may want to go back.
- Of twelve planted faults one was refused and one was not solved. All three real bugs and eight of the ten healed faults needed one word, the other two needed two. Cures of several words were only tried with faults that we planted.
- The largest machine in which we found and healed a bug had 4 GB of memory. That was done once, and the search took 14 minutes ([larger machines](results/large.md)). `splinter find` itself was not used above 512 MiB. The most processors we tried is 4.
- A cure is only as good as the health check. Nobody looks at what the check does not ask. [nginx showed us](bugs.md#a-third-bug-nginxs-limit_conn-after-a-worker-died) twice what that means.
- The order of the search was made on these same bugs. Other bugs may take longer, or not be found.
