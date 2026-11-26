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
    return 0


if __name__ == '__main__':
    raise SystemExit(demo())
