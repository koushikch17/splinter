#!/usr/bin/env python3
"""Takes 400 of the recorded words that differ, evenly spread, and the one that was wrong, for the picture on index.html.

usage: python3 try/make_words.py"""
import json
import lzma
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ENVOY = os.path.join(HERE, '..', 'judge', 'records', 'envoy')


def main():
    with lzma.open(os.path.join(ENVOY, 'words.txt.xz'), 'rt') as file:
        sick = [line.split()[1] for line in file if not line.startswith('page')]
    with open(os.path.join(ENVOY, 'certificate.json'), encoding='utf-8') as file:
        claim = json.load(file)
    with open(os.path.join(ENVOY, 'heal.json'), encoding='utf-8') as file:
        heal = json.load(file)
    wrong = claim['words'][0]
    other = [word for word in sick if word not in (wrong['sick'], '0' * 16)]
    made = {'words': other[::len(other) // 400][:400], 'differ': len(sick), 'sick': wrong['sick'], 'healthy': wrong['healthy'],
            'search': claim['trials'] - 24, 'held_us': heal['answer']['held_us']}
    with open(os.path.join(HERE, 'words.js'), 'w', encoding='utf-8', newline='\n') as file:
        file.write('// Made by try/make_words.py from the recorded run. Do not change it by hand.\nexport default ' + json.dumps(made) + ';\n')


if __name__ == '__main__':
    main()
