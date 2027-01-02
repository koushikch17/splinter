## Envoy issue 50320 on 10 new servers

| | |
|---|---|
| Every check good | 10 of 10 |
| The search found one word | 10 of 10 |
| Values found, sick and healthy | {('ffffffffffffffff', '0000000000000001'): 10} |
| Words that differed | 159282 to 174572 |
| Other words, each alone in a sick machine | cured 0 of 1000 {'sick': 983, 'void': 17} |
| Live heals | 1000 of 1000 |
| Answers on the connection that stayed open | 1000 |
| The running machine was held | 0.6 ms at the median, 1.1 ms at most |
| Time of a whole test | 109 to 143 s |

## 12 planted faults: the search found a cure that holds, and healed the running machine, in 8

| Fault | Result | Words | Machines tried | Cures | Breaks a healthy one | Other words cure | Seconds |
|---|---|---|---|---|---|---|---|
| too-few-clients | healed | 1 | 175 | 8 of 8 | 8 of 8 | 0 of 8 | 111 |
| no-memory-left | healed | 1 | 79 | 8 of 8 | 8 of 8 | 0 of 8 | 54 |
| waits-for-replicas | healed | 1 | 73 | 8 of 8 | 8 of 8 | 0 of 8 | 58 |
| clients-paused | refused, not healed | 1 | 1604 | 8 of 8 | 0 of 8 | 0 of 8 | 1959 |
| became-a-replica | healed | 1 | 193 | 8 of 8 | 8 of 8 | 0 of 8 | 104 |
| password-asked | healed | 1 | 69 | 8 of 8 | 8 of 8 | 0 of 8 | 55 |
| user-switched-off | healed | 1 | 76 | 8 of 8 | 8 of 8 | 0 of 8 | 45 |
| set-not-allowed | refused, not healed | 1 | 1608 | 8 of 8 | 0 of 8 | 0 of 8 | 854 |
| save-failed-once | refused, not healed | 5 | 1988 | 3 of 8 | 0 of 8 | 0 of 8 | 1871 |
| no-open-files-left | healed | 1 | 489 | 8 of 8 | 8 of 8 | 0 of 8 | 300 |
| no-ports-left | healed | 1 | 224 | 8 of 8 | 8 of 8 | 0 of 8 | 121 |
| redis-stopped | not-found, not healed |  | 2000 |  |  |  | 2819 |
