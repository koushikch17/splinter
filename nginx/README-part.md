## A third bug: nginx's limit_conn after a worker died

nginx counts the connections of `limit_conn` in memory that its processes share. A worker that is killed cannot take its connections off the count, so they stay counted although they are gone. The new worker goes on with the old count, and nginx answers 503 to new clients. A reload does not help. This is known: [a message on nginx's mailing list from 2012](https://mailman.nginx.org/pipermail/nginx/2012-April/033371.html) says that the numbers are not lowered when a worker crashes, and that an online upgrade clears them. We know of no ticket for it, and it is still so in nginx 1.29.8.

```bash
sudo -E env PATH=$PATH python3 nginx/test_nginx.py     # 2 to 8 minutes, depending on how soon the search finds it
```

The machine runs nginx from its own image with `limit_conn all 50`. One client is connected all the time and comes back when it is cut off. The healthy point is taken with only that client. Then 48 more come, the worker is killed with `kill -9`, and the first client comes back and gets the last place. From then on it is the only one connected, and every other client gets 503. The search is the one used for Envoy, without a change ([log](nginx/results/found-and-healed.txt)):

| Step | Result |
|---|---|
| Memory that differs | 1825 pages, 283069 words |
| Search | 345 machines, one word found: `656c696600320500` in the sick machine, `656c696600010500` in the healthy one |
| The healthy value in the sick machine | cured 8 of 8 |
| The sick value in the healthy machine | broken 8 of 8 |
| One other word in the sick machine | cured 0 of 8 |
| `nginx -s reload`, on a copy | still sick |
| A restart of nginx, on a copy | cures it, but cuts the connected client off |
| Safe heal of the running machine | healed at the first try, held for 1.3 ms |
| The limit afterwards | exact: with the one client, 49 more are let in and the 51st gets 503. A later one is let in |
| The connected client, and nginx's processes | never cut off, none restarted |

By reading nginx's code, the word fits its entry for this server: the length of the name (5), the count (50, or 1), and the first letters of the name (`file`).

On three new GitHub servers the same test passed on all three, after 97, 130 and 672 machines ([run](https://github.com/koushikch17/splinter/actions/runs/53092499800)).

Two limits:

- **The cure is the count of the healthy point.** It is right here because one client is connected in both points. With another number of clients, the count would be wrong by the difference after the heal. nginx also removes the entry when the count falls to 0, so a healthy point with nobody connected would have no entry, and one word could not be the cure.
- **Our first health check could be fooled.** It asked three clients one after another. Some wrong mixes cut off the connected client, which frees one place, and that looked healthy. In one look at a whole round, all four groups that passed were of this kind. The check now asks three clients at the same time, and in a whole round on another machine no wrong mix passed it.
