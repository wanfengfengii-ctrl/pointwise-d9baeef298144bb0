from contextlib import closing
from http.client import HTTPConnection
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from show.http import serve


_SAMPLES = Path(__file__).resolve().parents[1] / 'samples'


def load_sample(name):
    return json.loads((_SAMPLES / name).read_text(encoding='utf-8'))


class Loopback:
    """Send real requests and reopen the service at a completed request boundary."""

    def __init__(self, database, seed=None):
        self.database = Path(database)
        self.server = None
        self.thread = None
        self.start(seed)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.stop()

    def start(self, seed=None):
        self.server = serve(self.database, seed=seed)
        self.host, self.port = self.server.server_address
        self.thread = Thread(target=self.server.serve_forever,
                             kwargs={'poll_interval': 0.02}, daemon=True)
        self.thread.start()

    def stop(self):
        if self.server is None:
            return
        server, thread = self.server, self.thread
        self.server = self.thread = None
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        if thread.is_alive():
            raise RuntimeError('Loopback server did not stop')

    def restart(self, seed=None):
        self.stop()
        self.start(seed)

    def request(self, method, path, payload=None, *, status=200):
        raw = None if payload is None else json.dumps(payload).encode('utf-8')
        connection = HTTPConnection(self.host, self.port, timeout=10)
        with closing(connection):
            connection.request(method, path, body=raw, headers={'Content-Type': 'application/json'})
            response = connection.getresponse()
            actual_status = response.status
            data = response.read()
        if actual_status != status:
            raise AssertionError(f'{method} {path} expected {status}, received {actual_status}: {data!r}')
        return json.loads(data)

    def get(self, path, *, status=200):
        return self.request('GET', path, status=status)

    def post(self, path, payload, *, status=201):
        return self.request('POST', path, payload, status=status)

    def query(self, sql, params=()):
        uri = self.database.resolve().as_uri() + '?mode=ro'
        with closing(sqlite3.connect(uri, uri=True)) as db:
            return db.execute(sql, params).fetchall()


def translation(revision='r', text='潮水漫过码头。', beats=3, language='zh', source=None):
    return {'language': language, 'revision': revision, 'text': text, 'reading_beats': beats,
            'source': source or f'{language}-desk:{revision}'}


def occurrence(number, cue='line', *, language='zh', revision='r', program='p',
               reference_cue=None, reference_language=None):
    reference = None
    if revision is not None:
        reference = {'program': program, 'cue': reference_cue or cue,
                     'language': reference_language or language, 'revision': revision}
    return {'occurrence': number, 'cue': cue, 'language': language, 'translation': reference}


def schedule(entries):
    return [[entry['occurrence'], entry['status'], entry['interval']] for entry in entries]


def display_summary(rows):
    return [[row['occurrence'], row['display_seq'], row['source']['translation_source']] for row in rows]


def emit_scenario(case_id, input_data, expected, actual, downstream_expected, downstream_actual,
                  code_paths, oracle):
    evidence = {'case_id': case_id, 'input': input_data, 'expected': expected, 'actual': actual,
                'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
                'code_paths': code_paths, 'oracle': oracle}
    print('POINTWISE_SCENARIO ' + json.dumps(evidence, ensure_ascii=False), flush=True)


class ScenarioTest(unittest.TestCase):
    seed = {'programs': [{'program': 'p', 'title': '巡展港口'}, {'program': 'q', 'title': '下一站'}]}

    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.http = self.enterContext(Loopback(Path(directory) / 'captions.sqlite3', self.seed))

    def cue(self, cue='line', window=None, *, revisions=None, program='p', status=201):
        if window is None:
            window = [2, 8]
        if revisions is None:
            revisions = [translation()]
        return self.http.post(f'/programs/{program}/cues',
                              {'cue': cue, 'window': window, 'source': f'audio:{cue}',
                               'translations': revisions}, status=status)

    def draft(self, occurrences, *, languages=None, program='p', status=201):
        if languages is None:
            languages = {'zh': True}
        return self.http.post(f'/programs/{program}/drafts',
                              {'languages': languages, 'occurrences': occurrences}, status=status)

    def preview(self, draft):
        return self.http.get(f'/drafts/{draft["draft"]}/preview')

    def issue(self, draft, *, status=201):
        return self.http.post('/releases', {'draft': draft['draft']}, status=status)

    def start_show(self, release, *, status=201):
        return self.http.post('/shows', {'release': release['release']}, status=status)

    def advance(self, show, request, expected, *, status=200):
        return self.http.post(f'/shows/{show}/advance', {'request': request, 'expected': expected},
                              status=status)

    def finish(self, show, *, status=200):
        return self.http.post(f'/shows/{show}/finish', {}, status=status)

    def excerpt(self, finish):
        return self.http.get(f'/excerpts/{finish["excerpt"]}')

    def assert_no_release(self):
        self.assertEqual(self.http.query('SELECT COUNT(*) FROM releases'), [(0,)])
        self.assertEqual(self.http.query('SELECT COUNT(*) FROM release_entries'), [(0,)])


def _expect(actual, expected):
    if actual != expected:
        raise AssertionError(f'Expected {expected!r}, received {actual!r}')


def _bilingual_entry(http, program, number, cue, *, kept='zh', downgradable=True,
                     zh_rev='r', en_rev='r'):
    return {'occurrence': number, 'kept_language': kept, 'downgradable': downgradable,
            'translations': [
                {'program': program, 'cue': cue, 'language': 'zh', 'revision': zh_rev},
                {'program': program, 'cue': cue, 'language': 'en', 'revision': en_rev},
            ]}


def _register_dual(http, program, cue, window, *, zh_beats, en_beats,
                   zh_rev='r', en_rev='r'):
    http.post(f'/programs/{program}/cues', {
        'cue': cue, 'window': window, 'source': f'harbor-audio#{cue}',
        'translations': [
            translation(zh_rev, f'{cue}中文。', zh_beats, language='zh',
                        source=f'zh-desk:{cue}:{zh_rev}'),
            translation(en_rev, f'{cue} English.', en_beats, language='en',
                        source=f'en-desk:{cue}:{en_rev}'),
        ],
    })


def bilingual_demo(http, program):
    """Exercise bilingual sign-off: quota choice, forced-bilingual block and reopen replay."""
    # Three adjacent groups share one license window [2,10). Bilingual takes the
    # longer 3-beat route; the kept zh revision reads in 2 beats.
    for cue in ('g1', 'g2', 'g3'):
        _register_dual(http, program, cue, [2, 10], zh_beats=2, en_beats=3, zh_rev='short')
    draft = http.post(f'/programs/{program}/drafts', {
        'languages': {'zh': True, 'en': True},
        'occurrences': [
            {'occurrence': n, 'cue': cue, 'language': 'zh',
             'translation': {'program': program, 'cue': cue, 'language': 'zh', 'revision': 'short'}}
            for n, cue in (('1', 'g1'), ('2', 'g2'), ('3', 'g3'))],
    })
    entries = [_bilingual_entry(http, program, n, cue, zh_rev='short')
               for n, cue in (('1', 'g1'), ('2', 'g2'), ('3', 'g3'))]
    sign_path = f'/drafts/{draft["draft"]}/bilingual-releases'

    # The stage manager first tries to keep every group bilingual; the quota is
    # the real blocker even though a plan exists with one downgrade.
    refused = http.post(sign_path, {'max_downgrades': 0, 'entries': entries}, status=409)
    _expect(refused['error'], 'bilingual_plan_blocked')
    _expect(refused['diagnostics'][0]['code'], 'downgrade_quota')
    _expect(refused['diagnostics'][0]['required_downgrades'], 1)

    # One downgrade allowed: earlier groups stay bilingual and yield the quota,
    # so only the latest group drops to its kept single language.
    signed = http.post(sign_path, {'max_downgrades': 1, 'entries': entries})
    modes = [[e['occurrence'], e['mode'], e['interval']] for e in signed['entries']]
    _expect(modes, [['1', 'bilingual', [2, 5]], ['2', 'bilingual', [5, 8]],
                    ['3', 'monolingual', [8, 10]]])
    _expect(signed['downgrades_used'], 1)
    _expect(http.get(f'/releases/{signed["release"]}'), signed)

    # A forced-bilingual group whose bilingual duration overflows its own window
    # cannot be signed at all; the diagnostic names the unsatisfiable window.
    _register_dual(http, program, 'forced', [2, 7], zh_beats=6, en_beats=2)
    forced_draft = http.post(f'/programs/{program}/drafts', {
        'languages': {'zh': True, 'en': True},
        'occurrences': [{'occurrence': 'F', 'cue': 'forced', 'language': 'en',
                         'translation': {'program': program, 'cue': 'forced',
                                         'language': 'en', 'revision': 'r'}}]})
    forced_entry = [_bilingual_entry(http, program, 'F', 'forced', kept='en',
                                     downgradable=False)]
    blocked = http.post(f'/drafts/{forced_draft["draft"]}/bilingual-releases',
                        {'max_downgrades': 0, 'entries': forced_entry}, status=409)
    _expect(blocked['diagnostics'][0]['code'], 'bilingual_required')
    _expect(blocked['diagnostics'][0]['window'], [2, 7])
    # No release rows are written for a refused sign-off.
    _expect(http.query('SELECT COUNT(*) FROM bilingual_releases'), [(1,)])

    # Drive the signed release on the floor. One group forms one actual first
    # execution; the bilingual rows carry both adopted source routes.
    opened = http.post('/shows', {'release': signed['release']})
    show_path = f'/shows/{opened["show"]}'
    advance = show_path + '/advance'
    first = http.post(advance, {'request': 'desk-1', 'expected': '1'}, status=200)
    _expect([c['language'] for c in first['captions']], ['zh', 'en'])
    _expect([c['source']['translation_source'] for c in first['captions']],
            ['zh-desk:g1:short', 'en-desk:g1:r'])
    # The desk loses the answer: reopen and replay the same request number to
    # retrieve the original group, then verify both routes again.
    http.restart()
    replay = http.post(advance, {'request': 'desk-1', 'expected': '1'}, status=200)
    _expect(replay, first)
    _expect(http.query(
        'SELECT COUNT(*) FROM display_facts WHERE show = ?', (opened['show'],)), [(1,)])
    # A re-sent translation revision never changes the frozen sign-off or shown rows.
    http.post(f'/programs/{program}/cues', {
        'cue': 'g1', 'window': [2, 10], 'source': 'harbor-audio#g1',
        'translations': [translation('late', '迟到的新译文。', 1, language='zh',
                                     source='zh-late:g1')]})
    _expect(http.get(f'/releases/{signed["release"]}'), signed)
    http.post(advance, {'request': 'desk-2', 'expected': '2'}, status=200)
    third = http.post(advance, {'request': 'desk-3', 'expected': '3'}, status=200)
    _expect(third['languages'], ['zh'])
    finish = http.post(show_path + '/finish', {}, status=200)
    excerpt = http.get(f'/excerpts/{finish["excerpt"]}')
    summary = [[row['occurrence'], row['mode'],
                [c['language'] for c in row['captions']]] for row in excerpt['rows']]
    _expect(summary, [['1', 'bilingual', ['zh', 'en']], ['2', 'bilingual', ['zh', 'en']],
                      ['3', 'monolingual', ['zh']]])
    emit_scenario('v9.bilingual_tour', {'quota': 1},
                  [['1', 'bilingual'], ['2', 'bilingual'], ['3', 'monolingual']],
                  [[e['occurrence'], e['mode']] for e in signed['entries']],
                  ['zh', 'en'], excerpt['rows'][0]['languages'],
                  ['bilingual/plan.py', 'bilingual/issue.py', 'show/advance.py',
                   'close/excerpts.py'],
                  'Keep the most bilingual groups, push the single downgrade latest, '
                  'reject forced-bilingual overflow and replay both source routes after reopen.')
    return signed, excerpt


def demo():
    catalog = load_sample('catalog.json')
    day = load_sample('workday.json')
    expected = day['expected']
    program = day['program']
    with TemporaryDirectory() as directory:
        with Loopback(Path(directory) / 'workday.sqlite3', catalog) as http:
            before = http.query('SELECT program, cue, language, revision FROM translations ORDER BY 1, 2, 3, 4')
            http.restart(catalog)
            _expect(http.query('SELECT program, cue, language, revision FROM translations ORDER BY 1, 2, 3, 4'), before)

            draft = http.post(f'/programs/{program}/drafts', day['original'])
            preview = http.get(f'/drafts/{draft["draft"]}/preview')
            planned = schedule(preview['entries'])
            _expect(planned, expected['original_schedule'])
            _expect(preview['diagnostics'], [])
            release = http.post('/releases', {'draft': draft['draft']})
            _expect(schedule(release['entries']), planned)

            edit = http.post(f'/programs/{program}/cues', day['edit_cue'])
            _expect(edit['translations'], [{'language': 'zh', 'revision': 'evening'}])
            next_draft = http.post(f'/programs/{program}/drafts', day['next_draft'])
            next_release = http.post('/releases', {'draft': next_draft['draft']})
            _expect(schedule(next_release['entries']), expected['next_schedule'])
            original = http.get(f'/releases/{release["release"]}')
            _expect(original, release)

            opened = http.post('/shows', {'release': release['release']})
            _expect(opened['next_occurrence'], 'A')
            show_path = f'/shows/{opened["show"]}'
            path = show_path + '/advance'
            a = http.post(path, {'request': 'desk-a', 'expected': 'A'}, status=200)
            _expect(a['next_occurrence'], 'B')
            early_c = http.post(path, {'request': 'early-c', 'expected': 'C'}, status=409)
            _expect(early_c['next_occurrence'], 'B')
            b_request = {'request': 'desk-b', 'expected': 'B'}
            b = http.post(path, b_request, status=200)
            _expect(b['display_seq'], 2)
            http.restart()
            _expect(http.post(path, b_request, status=200), b)
            early_close = http.post(show_path + '/finish', {}, status=409)
            _expect(early_close['error'], 'show_incomplete')
            c = http.post(path, {'request': 'desk-c', 'expected': 'C'}, status=200)
            _expect(c['next_occurrence'], None)
            finish = http.post(show_path + '/finish', {}, status=200)
            archived = http.get(f'/excerpts/{finish["excerpt"]}')
            actual = display_summary(archived['rows'])
            _expect(actual, expected['display'])
            _expect(archived['release'], release['release'])
            _expect(archived['draft'], draft['draft'])
            _expect(http.post(show_path + '/finish', {}, status=200), finish)
            emit_scenario('v3.optional_blank', day['original'], expected['original_schedule'], planned,
                          expected['display'], actual,
                          ['timing/layout.py', 'release/snapshots.py', 'show/advance.py', 'close/excerpts.py'],
                          'Hand schedule 2+3=5, skip O, 5+3=8 and 8+3=11; count the three displayed rows.')
            print(json.dumps({'original_release': release['release'], 'next_release': next_release['release'],
                              'preview': planned, 'next_schedule': schedule(next_release['entries']),
                              'first_receipt_b': b, 'excerpt': archived}, ensure_ascii=False, indent=2))

            bilingual_signed, bilingual_excerpt = bilingual_demo(http, program)
            print(json.dumps({'bilingual_release': bilingual_signed['release'],
                              'bilingual_modes': [[e['occurrence'], e['mode'], e['interval']]
                                                  for e in bilingual_signed['entries']],
                              'bilingual_excerpt_rows': len(bilingual_excerpt['rows'])},
                             ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(demo())
