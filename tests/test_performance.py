from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from tests.loopback import ScenarioTest, display_summary, emit_scenario, occurrence, translation


class PerformanceTests(ScenarioTest):
    def open_program(self, order=('A', 'B', 'C'), *, optional=False):
        self.cue(window=[2, 12], revisions=[translation(), translation('bell', '钟声回荡。', 2)])
        occurrences = [occurrence(number, revision='bell' if number == 'M' else 'r') for number in order]
        languages = {'zh': True}
        if optional:
            self.cue('aside', [10, 11], revisions=[])
            occurrences.insert(1, occurrence('O', 'aside', language='en', revision=None))
            languages['en'] = False
        draft = self.draft(occurrences, languages=languages)
        release = self.issue(draft)
        opened = self.start_show(release)
        self.assertEqual(opened['next_occurrence'], order[0])
        return opened['show'], release

    def facts(self, show):
        return self.http.query('''
            SELECT occurrence, display_seq FROM display_facts WHERE show = ? ORDER BY display_seq
        ''', (show,))

    def test_v6_reject_out_of_order(self):
        show, _ = self.open_program()
        self.advance(show, 'a', 'A')
        rejected = self.advance(show, 'early-c', 'C', status=409)
        self.assertEqual(rejected['error'], 'unexpected_occurrence')
        self.assertEqual(rejected['next_occurrence'], 'B')
        self.assertEqual(self.facts(show), [('A', 1)])
        self.assertEqual(self.http.query('SELECT position FROM shows WHERE show = ?', (show,)), [(1,)])
        self.assertEqual(self.http.query('SELECT request FROM advance_receipts WHERE show = ?', (show,)), [('a',)])
        b = self.advance(show, 'b', 'B')
        self.assertEqual((b['occurrence'], b['display_seq']), ('B', 2))
        self.assertEqual(b['next_occurrence'], 'C')
        emit_scenario('v6', {'order': ['A', 'B', 'C'], 'attempted': 'C', 'already_shown': ['A']},
                      'B', rejected['next_occurrence'], ['B', 2], [b['occurrence'], b['display_seq']],
                      ['release/snapshots.py', 'show/advance.py', 'show/display_log.py'],
                      'A consumes ordinal 1; an out-of-order request leaves ordinal 2 for B.')

    def test_v6_optional_next(self):
        show, _ = self.open_program(optional=True)
        a = self.advance(show, 'a', 'A')
        self.assertEqual(a['next_occurrence'], 'B')
        self.assertEqual(self.advance(show, 'early-c', 'C', status=409)['next_occurrence'], 'B')
        self.assertEqual(self.facts(show), [('A', 1)])
        b = self.advance(show, 'b', 'B')
        self.assertEqual((b['occurrence'], b['display_seq']), ('B', 2))
        self.advance(show, 'c', 'C')
        rows = self.excerpt(self.finish(show))['rows']
        self.assertEqual([row['occurrence'] for row in rows], ['A', 'B', 'C'])

    def test_v7_restart_replay(self):
        show, release = self.open_program()
        a = self.advance(show, 'a', 'A')
        self.http.restart()
        replay = self.advance(show, 'a', 'A')
        self.assertEqual(replay, a)
        self.assertEqual(self.facts(show), [('A', 1)])
        self.advance(show, 'b', 'B')
        self.advance(show, 'c', 'C')
        excerpt = self.excerpt(self.finish(show))
        self.assertEqual(excerpt['release'], release['release'])
        self.assertEqual(excerpt['draft'], release['draft'])
        expected = [['A', 1, 'zh-desk:r'], ['B', 2, 'zh-desk:r'], ['C', 3, 'zh-desk:r']]
        actual = display_summary(excerpt['rows'])
        self.assertEqual(actual, expected)
        self.assertEqual([row['source'] for row in excerpt['rows']],
                         [row['source'] for row in release['entries']])
        emit_scenario('v7', {'order': ['A', 'B', 'C'], 'replayed': 'a', 'reopened': True},
                      1, replay['display_seq'], expected, actual,
                      ['show/receipts.py', 'show/advance.py', 'close/excerpts.py'],
                      'A retains ordinal 1 across restart and appears exactly once before B and C.')

    def test_v7_completed_replay(self):
        show, _ = self.open_program()
        a = self.advance(show, 'a', 'A')
        self.advance(show, 'b', 'B')
        self.advance(show, 'c', 'C')
        self.assertEqual(self.advance(show, 'new', 'C', status=409)['error'], 'show_complete')
        finish = self.finish(show)
        excerpt = self.excerpt(finish)
        self.http.restart()
        self.assertEqual(self.advance(show, 'a', 'A'), a)
        self.assertEqual(self.excerpt(finish), excerpt)
        self.assertEqual(self.facts(show), [('A', 1), ('B', 2), ('C', 3)])

    def test_v7_request_conflict(self):
        show, _ = self.open_program()
        a = self.advance(show, 'same', 'A')
        conflict = self.advance(show, 'same', 'B', status=409)
        self.assertEqual(conflict['error'], 'request_conflict')
        self.assertEqual(self.facts(show), [('A', 1)])
        self.assertEqual(self.advance(show, 'new', 'B')['display_seq'], 2)
        self.assertEqual(self.advance(show, 'same', 'A'), a)

    def test_v7_concurrent_retry(self):
        show, _ = self.open_program()
        start = Barrier(2, timeout=5)

        def push():
            start.wait()
            return self.advance(show, 'a', 'A')

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(push)
            second = pool.submit(push)
            a, replay = first.result(timeout=15), second.result(timeout=15)
        self.assertEqual(a, replay)
        self.assertEqual((a['occurrence'], a['display_seq']), ('A', 1))
        self.assertEqual(self.facts(show), [('A', 1)])
        self.assertEqual(self.http.query('SELECT COUNT(*) FROM advance_receipts WHERE show = ?', (show,)), [(1,)])
        self.advance(show, 'b', 'B')
        self.advance(show, 'c', 'C')
        rows = self.excerpt(self.finish(show))['rows']
        self.assertEqual([row['display_seq'] for row in rows], [1, 2, 3])
        self.assertEqual([row['occurrence'] for row in rows], ['A', 'B', 'C'])

    def test_v7_excerpt_order(self):
        show, release = self.open_program(order=('Z', 'A', 'M'))
        z = self.advance(show, 'z', 'Z')
        self.http.restart()
        self.assertEqual(self.advance(show, 'z', 'Z'), z)
        a = self.advance(show, 'a', 'A')
        self.assertEqual(z['text'], a['text'])
        self.advance(show, 'm', 'M')
        rows = self.excerpt(self.finish(show))['rows']
        expected = [['Z', 1, 'zh-desk:r'], ['A', 2, 'zh-desk:r'], ['M', 3, 'zh-desk:bell']]
        actual = display_summary(rows)
        self.assertEqual(actual, expected)
        self.assertEqual([row['source'] for row in rows], [row['source'] for row in release['entries']])
        self.assertEqual(self.facts(show), [('Z', 1), ('A', 2), ('M', 3)])
        emit_scenario('v7.excerpt_order', {'submission_order': ['Z', 'A', 'M'], 'replayed': 'Z'},
                      [['Z', 1], ['A', 2], ['M', 3]], [list(fact) for fact in self.facts(show)],
                      expected, actual,
                      ['show/display_log.py', 'close/excerpts.py', 'close/lookup.py'],
                      'Number successful displays in submission order, keeping the shared revision for Z and A.')

    def test_v8_early_finish(self):
        show, _ = self.open_program()
        self.advance(show, 'a', 'A')
        self.advance(show, 'b', 'B')
        rejected = self.finish(show, status=409)
        self.assertEqual(rejected['error'], 'show_incomplete')
        self.assertEqual(self.http.query('SELECT excerpt FROM excerpts'), [])
        self.advance(show, 'c', 'C')
        rows = self.excerpt(self.finish(show))['rows']
        actual = [[row['occurrence'], row['display_seq']] for row in rows]
        expected = [['A', 1], ['B', 2], ['C', 3]]
        self.assertEqual(actual, expected)
        emit_scenario('v8', {'show': show, 'already_shown': ['A', 'B'], 'next': 'C'},
                      'show_incomplete', rejected['error'], expected, actual,
                      ['close/eligibility.py', 'close/finalize.py', 'show/display_log.py'],
                      'The third fixed appearance must have a display fact before any excerpt can be frozen.')

    def test_v8_repeat_finish(self):
        show, _ = self.open_program(order=('A',))
        self.advance(show, 'a', 'A')
        closed = self.finish(show)
        excerpt = self.excerpt(closed)
        self.http.restart()
        self.assertEqual(self.finish(show), closed)
        self.assertEqual(self.excerpt(closed), excerpt)
        self.assertEqual(self.http.query('SELECT excerpt, show FROM excerpts'), [(closed['excerpt'], show)])

    def test_v8_empty_show(self):
        self.cue('aside', [10, 11], revisions=[])
        draft = self.draft([occurrence('O', 'aside', language='en', revision=None)], languages={'en': False})
        release = self.issue(draft)
        self.assertEqual(release['entries'][0]['status'], 'skipped')
        opened = self.start_show(release)
        self.assertIsNone(opened['next_occurrence'])
        excerpt = self.excerpt(self.finish(opened['show']))
        self.assertEqual(excerpt['rows'], [])
        self.assertEqual(excerpt['release'], release['release'])
        self.assertEqual(self.facts(opened['show']), [])

    def test_v8_unknown_excerpt(self):
        show, _ = self.open_program(order=('A',))
        self.advance(show, 'a', 'A')
        closed = self.finish(show)
        self.assertEqual(self.excerpt(closed)['show'], show)
        rejected = self.http.get(f'/excerpts/{closed["excerpt"] + 1}', status=404)
        self.assertEqual(rejected['error'], 'unknown_excerpt')
