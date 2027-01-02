#!/usr/bin/env python3
"""Tests the checker: a good record must pass, and one that was changed must not.

usage: python3 judge/recount/test_recount.py RECOUNT FOLDER...        RECOUNT is the built program, FOLDER a record

Each change is made to a copy of a real record. A record of words that each cure alone is made up here, until there is a
real one. The last ones are changes that the checker cannot notice: they are
listed so that nobody believes it can."""
import copy
import json
import lzma
import os
import subprocess
import sys
import tempfile


def load(folder):
    record = {}
    for name in ('words.txt', 'copies.jsonl', 'more.jsonl', 'certificate.json', 'heal.json'):
        path = f'{folder}/{name}'
        if os.path.exists(path + '.xz'):
            with lzma.open(path + '.xz', 'rt') as file:
                record[name] = file.read()
        elif os.path.exists(path):
            with open(path) as file:
                record[name] = file.read()
    for name in ('copies.jsonl', 'more.jsonl'):
        if name in record:
            record[name] = [json.loads(line) for line in record[name].splitlines()]
    return {'claim': json.loads(record['certificate.json']), 'heal': json.loads(record['heal.json']), 'copies': record['copies.jsonl'],
            'more': record.get('more.jsonl', []), 'words': record['words.txt'].splitlines()}


def ask(program, record):
    with tempfile.TemporaryDirectory() as folder:
        for name, text in (('words.txt', '\n'.join(record['words'])), ('certificate.json', json.dumps(record['claim'])), ('heal.json', json.dumps(record['heal'])),
                           ('copies.jsonl', '\n'.join(map(json.dumps, record['copies']))), ('more.jsonl', '\n'.join(map(json.dumps, record['more'])))):
            with open(f'{folder}/{name}', 'w') as file:
                file.write(text)
        ran = subprocess.run([program, folder], capture_output=True, text=True)
        return ran.returncode == 0, [line for line in ran.stdout.splitlines() if line.startswith('WRONG')]


def pick(record, part=None, outcome=None, n=0, of='copies'):
    found = [one for one in record[of] if (part is None or one['part'] == part) and (outcome is None or one['outcome'] == outcome)]
    return found[n]


def line_of(record, at):
    """Where a word is in words.txt."""
    page = record['words'].index(f'page {at // 4096 * 4096:x}')
    return next(n for n in range(page + 1, len(record['words'])) if record['words'][n].startswith(f'{at % 4096:x} '))


def named(record):
    return record['claim']['words'][0]


# ---- what must be noticed ----

def sick_value(r): named(r)['sick'] = '00000000000000ff'
def moved(r): named(r)['at'] += 8


def value_in_the_memory(r):
    n = line_of(r, named(r)['at'])
    r['words'][n] = ' '.join([*r['words'][n].split()[:2], '0000000000000007'])


def word_gone(r): del r['words'][line_of(r, named(r)['at']) + 1]
def better_count(r): r['claim']['proof']['cure'] = [9, 9]
def fewer_trials(r): r['claim']['trials'] -= 1
def other_verdict(r): r['claim']['verdict'] = 'refused'
def sick_copy_gone(r): r['copies'].remove(pick(r, 'search', 'sick', 3))       # not the first one: that is not noticed, see below


def sick_copy_gone_and_sum_changed(r):
    sick_copy_gone(r)
    r['claim']['trials'] -= 1


def void_copy_gone(r): r['copies'].remove(pick(r, 'search', 'void'))
def one_cure_failed(r): pick(r, 'cure')['outcome'] = 'sick'


def one_cure_failed_and_told(r):
    one_cure_failed(r)
    r['claim']['proof']['cure'] = [7, 8]


def failed_cure_as_void(r):
    pick(r, 'cure')['outcome'] = 'void'
    r['claim']['void'] += 1
    r['claim']['proof']['cure'] = [7, 7]


def reverse_did_nothing(r): pick(r, 'reverse')['outcome'] = 'healthy'


def other_word_cured(r):
    pick(r, 'random', 'sick')['outcome'] = 'healthy'
    r['claim']['proof']['random'] = [1, 8]


def group_cured(r): pick(r, 'search', 'sick')['outcome'] = 'healthy'
def linux_again(r): pick(r, 'cure')['start_id'] = '7fffdeadb000'
def no_start(r): del pick(r, 'search', 'sick')['start_id']
def more_put_in(r): pick(r, 'cure')['take'].append(pick(r, 'random')['take'][0])
def not_differing(r): pick(r, 'search', 'sick')['take'].append([8, 8])


def one_twice(r):
    search = [n for n, one in enumerate(r['copies']) if one['part'] == 'search' and one['outcome'] == 'sick']
    r['copies'][search[1]] = copy.deepcopy(r['copies'][search[0]])


def void_as_sick(r): pick(r, 'search', 'void')['outcome'] = 'sick'
def control_sick(r): pick(r, 'control', 'healthy')['outcome'] = 'sick'
def besides_gone(r): r['more'].remove(pick(r, outcome='sick', n=3, of='more'))
def heal_wrote_other(r): r['heal']['answer']['words'][0]['now'] = '0000000000000000'
def heal_started_again(r): r['heal']['after']['start_id'] = '7fffdeadb000'
def heal_program_new(r): r['heal']['after']['programs'] = r['heal']['after']['programs'].replace('4', '5')
def heal_not_healthy(r): r['heal']['after']['health'] = 'sick'


def heal_lost_something(r):
    first = next(iter(r['heal']['kept'].values()))
    first['after'] = 'DEAD'


NOTICED = [
    (sick_value, 'the sick value of the named word is another one in the claim'), (moved, 'the claim names the word beside it'),
    (value_in_the_memory, 'the healthy value of the named word is another one in the memory'), (word_gone, 'a word is taken out of the memory'),
    (better_count, 'the claim says 9 of 9 cures'), (fewer_trials, 'the claim says one copy fewer was tried'), (other_verdict, 'the verdict is swapped'),
    (sick_copy_gone, 'a copy that stayed sick is left out'), (sick_copy_gone_and_sum_changed, 'a copy that stayed sick is left out, and the sum is made to fit'),
    (void_copy_gone, 'a copy that said nothing is left out'), (one_cure_failed, 'one copy of the proof was not cured'),
    (one_cure_failed_and_told, 'one copy of the proof was not cured, the count says so, the verdict does not'),
    (failed_cure_as_void, 'one copy of the proof is called void, and all counts are made to fit'), (reverse_did_nothing, 'a healthy machine stayed healthy with the sick value'),
    (other_word_cured, 'another word cured, the count says so, the verdict does not'), (group_cured, 'a group without the word cured'),
    (linux_again, 'a cured copy had started its Linux again'), (no_start, 'a counted copy does not say which start it had'), (more_put_in, 'a copy of the proof got one word more'),
    (not_differing, 'a copy got a word that does not differ'), (one_twice, 'one copy is there twice, in the place of another'), (void_as_sick, 'a copy that said nothing is called sick'),
    (control_sick, 'the untouched healthy copy was sick'), (besides_gone, 'one of the copies asked besides is left out'), (heal_wrote_other, 'the heal wrote another value'),
    (heal_started_again, 'the running machine had started again'), (heal_program_new, 'a program of the running machine was restarted'),
    (heal_not_healthy, 'the running machine was not healthy after it'), (heal_lost_something, 'the running machine lost its connection')]


# ---- what cannot be noticed ----

def unnamed_value(r):
    n = next(n for n, line in enumerate(r['words']) if not line.startswith('page') and n != line_of(r, named(r)['at']))
    r['words'][n] = ' '.join([*r['words'][n].split()[:2], 'abcdefabcdef1234'])


def smaller_group(r):
    one = next(one for one in r['copies'] if one['part'] == 'search' and one['outcome'] == 'sick' and len(one['take']) > 1)
    one['take'].pop()


def two_swapped(r):
    one, other = pick(r, 'search', 'sick'), pick(r, 'search', 'void')
    one['outcome'], other['outcome'] = 'void', 'sick'
    other['start_id'] = one['start_id']


def last_one_gone(r):
    last = max((one for one in r['copies'] if one['part'] == 'random'), key=lambda one: one['id'])
    first = min((one for one in r['copies'] if one['part'] == 'search'), key=lambda one: one['id'])
    if first['outcome'] == 'healthy' or last is first:
        raise SystemExit('this record has no first copy to leave out')
    r['copies'].remove(first)
    r['claim']['trials'] -= 1
    r['claim']['void'] -= first['outcome'] == 'void'


def other_name(r): named(r)['name'] = 'another program'
def other_time(r): pick(r, 'search')['ms'] = 1


MISSED = [
    (unnamed_value, 'the value of a word that is not named is changed'), (smaller_group, 'one piece is taken out of a group that stayed sick'),
    (two_swapped, 'a sick and a void copy of the search change places, with the start made to fit'),
    (last_one_gone, 'the very first copy is left out, and the sums are made to fit'), (other_name, 'the word is given another name'), (other_time, 'the time a copy took is changed')]


# ---- words that each cure alone ----

ONE, TWO = 0x5008, 0x7010


def each_alone():
    """A made-up record of two words that each cure alone, as `splinter find --record` writes it."""
    differing = [page + 8 * n for page in (0x5000, 0x6000, 0x7000) for n in range(8)]
    lines = [line for page in (0x5000, 0x6000, 0x7000) for line in [f'page {page:x}', *(f'{at % 4096:x} {5:016x} {9:016x}' for at in differing if at // 4096 == page // 4096)]]
    spare = [at for at in differing if at not in (ONE, TWO)]
    copies = [{'id': 0, 'part': 'control', 'base': base, 'take': [], 'outcome': base, 'start_id': 'abc'} for base in ('healthy', 'sick')]

    def tried(part, base, words, outcome, times=1):
        for _ in range(times):
            copies.append({'id': len(copies) - 1, 'part': part, 'base': base, 'take': [[at, 8] for at in words], 'outcome': outcome, 'start_id': 'abc'})

    tried('search', 'sick', spare[:7], 'sick')
    for words, broken in (([ONE], 'healthy'), ([TWO], 'healthy'), ([ONE, TWO], 'sick')):
        if len(words) == 1:
            tried('search', 'sick', words, 'healthy')
        tried('cure', 'sick', words, 'healthy', 8)
        tried('reverse', 'healthy', words, broken, 8)
        for n in range(8):
            tried('random', 'sick', spare[n:n + len(words)], 'sick')
    claim = {'verdict': 'found', 'words': [{'at': at, 'sick': f'{5:016x}', 'healthy': f'{9:016x}', 'name': ''} for at in (ONE, TWO)],
             'trials': len(copies) - 2, 'void': 0, 'proof': {'cure': [8, 8], 'reverse': [8, 8], 'random': [0, 8]},
             'alone': [{'at': at, 'cure': [8, 8], 'without': [8, 8]} for at in (ONE, TWO)],
             'differing': {'words': len(differing), 'pages': 3}, 'besides': 0}
    machine = {'start_id': 'abc', 'programs': '1'}
    heal = {'before': {'health': 'sick', **machine}, 'after': {'health': 'healthy', **machine}, 'kept': {},
            'answer': {'healed': True, 'held_us': 1000, 'words': [{'at': at, 'now': f'{9:016x}'} for at in (ONE, TWO)]}}
    return {'claim': claim, 'heal': heal, 'copies': copies, 'more': [], 'words': lines}


def with_words(record, part, *words):
    return next(one for one in record['copies'] if one['part'] == part and [at for at, _ in one['take']] == [*words])


def not_told(r): del r['claim']['alone']
def one_not_told(r): r['claim']['alone'].pop()
def one_alone_failed(r): with_words(r, 'cure', ONE)['outcome'] = 'sick'
def one_alone_broke(r): with_words(r, 'reverse', TWO)['outcome'] = 'sick'
def both_did_nothing(r): with_words(r, 'reverse', ONE, TWO)['outcome'] = 'healthy'
def never_alone(r): with_words(r, 'search', TWO)['take'] = [[0x6000, 8]]
def third_word_cured(r): r['copies'][2]['outcome'] = 'healthy'


def one_alone_failed_and_told(r):
    one_alone_failed(r)
    r['claim']['alone'][0]['cure'] = [7, 8]


def one_alone_not_tried(r):
    for one in r['copies']:
        if one['part'] in ('cure', 'reverse') and one['take'] == [[ONE, 8]]:
            one['part'] = 'search'


ALONE_NOTICED = [
    (not_told, 'the claim does not say that each word cures alone'), (one_not_told, 'the claim says it of one word only'),
    (one_alone_failed, 'one of the words alone did not cure once'), (one_alone_failed_and_told, 'one of the words alone did not cure once, and the count says so'),
    (one_alone_broke, 'one of the words alone broke a healthy machine once'), (both_did_nothing, 'a healthy machine stayed healthy with both sick values'),
    (never_alone, 'the search never came down to one of the words'), (third_word_cured, 'a group with neither word cured'),
    (one_alone_not_tried, 'one of the words has no proof of its own')]


def said_of_one(r):
    """A record of one word that claims to be of the other kind, to get the other rules."""
    r['claim']['alone'] = [{'at': named(r)['at'], 'cure': [8, 8], 'without': [8, 8]}]


NOTICED.append((said_of_one, 'the claim calls a single word one of several that each cure alone'))


def main():
    program, failed = sys.argv[1], 0
    made_up = each_alone()
    for change, what in [(None, 'a made-up record of two words that each cure alone passes'), *ALONE_NOTICED]:
        changed = copy.deepcopy(made_up)
        if change:
            change(changed)
        good, wrong = ask(program, changed)
        fine = good == (change is None)
        failed += not fine
        print('ok  ' if fine else 'FAIL', *(['noticed:    ' if not good else 'NOT noticed:'] if change else []), what, f'-> {wrong[0][7:]}' if wrong else '')
    for folder in sys.argv[2:]:
        record = load(folder)
        good, wrong = ask(program, record)
        print('ok  ' if good else 'FAIL', f'{folder}: the record as it is passes', *wrong)
        failed += not good
        for changes, wanted in ((NOTICED, True), (MISSED, False)):
            for change, what in changes:
                if change is besides_gone and not record['more']:
                    continue
                changed = copy.deepcopy(record)
                change(changed)
                good, wrong = ask(program, changed)
                fine = good != wanted
                failed += not fine
                print('ok  ' if fine else 'FAIL', 'noticed:    ' if not good else 'NOT noticed:', what, f'-> {wrong[0][7:]}' if wrong else '')
    print(f'{len(NOTICED)} changes are noticed, and {len(ALONE_NOTICED)} of words that each cure alone, {len(MISSED)} are known not to be' if not failed else f'{failed} failed')
    return bool(failed)


if __name__ == '__main__':
    sys.exit(main())
