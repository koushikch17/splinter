"""Adds up the results of break.mjs: python3 sum.py FILE.jsonl ..."""
import collections
import json
import sys

results = [json.loads(line) for name in sys.argv[1:] for line in open(name, encoding='utf8')]
print(len(results), 'faults')
for end, count in collections.Counter(one['end'] for one in results).most_common():
    print(f'{count:5} {end}')
groups = collections.defaultdict(collections.Counter)
for one in results:
    groups[one['group']][one['end']] += 1
for group, ends in groups.items():
    print(f'{group}:', ', '.join(f'{count} {end}' for end, count in ends.items()))
for one in results:
    if one['end'] not in ('healed', 'no harm', 'no valid answer'):
        print(one['name'], '|', one['end'], '|', one.get('symptom') or '', one.get('strict') or '', one.get('control') or '', one.get('copies') or '', one.get('seconds') or '')
