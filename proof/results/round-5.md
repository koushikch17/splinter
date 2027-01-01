## Envoy issue 50320 on 10 new servers

| | |
|---|---|
| Every check good | 10 of 10 |
| The search found one word | 10 of 10 |
| Values found, sick and healthy | {('ffffffffffffffff', '0000000000000001'): 10} |
| Words that differed | 157493 to 190870 |
| Other words, each alone in a sick machine | cured 0 of 1000 {'sick': 993, 'void': 7} |
| Live heals | 1000 of 1000 |
| Answers on the connection that stayed open | 1000 |
| The running machine was held | 0.6 ms at the median, 1.5 ms at most |
| Time of a whole test | 113 to 143 s |

## 12 planted faults: the search found a cure that holds, and healed the running machine, in 8

| Fault | Result | Words | Machines tried | Cures | Breaks a healthy one | Other words cure | Seconds |
|---|---|---|---|---|---|---|---|
| too-few-clients | healed | 1 | 89 | 8 of 8 | 8 of 8 | 0 of 8 | 71 |
| no-memory-left | healed | 1 | 74 | 8 of 8 | 8 of 8 | 0 of 8 | 57 |
| waits-for-replicas | healed | 1 | 87 | 8 of 8 | 8 of 8 | 0 of 8 | 72 |
| clients-paused | refused, not healed | 1 | 306 | 8 of 8 | 0 of 8 | 0 of 8 | 234 |
| became-a-replica | healed | 1 | 185 | 8 of 8 | 8 of 8 | 0 of 8 | 89 |
| password-asked | healed | 1 | 73 | 8 of 8 | 8 of 8 | 0 of 8 | 59 |
| user-switched-off | healed | 1 | 78 | 8 of 8 | 8 of 8 | 0 of 8 | 81 |
| set-not-allowed | refused, not healed | 1 | 73 | 8 of 8 | 0 of 8 | 0 of 8 | 48 |
| save-failed-once | refused, not healed | 2 | 875 | 4 of 8 | 0 of 8 | 0 of 8 | 278 |
| no-open-files-left | healed | 1 | 101 | 8 of 8 | 8 of 8 | 0 of 8 | 119 |
| no-ports-left | healed | 1 | 216 | 8 of 8 | 8 of 8 | 0 of 8 | 85 |
| redis-stopped | no result | | | | | | |
