from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from tests.loopback import ScenarioTest, emit_scenario, occurrence, translation
from tests.test_bilingual import bi_entry


class BilingualShowTests(ScenarioTest):
    def cue_both(self, cue, window, *, zh_beats=3, en_beats=3, zh_rev='r', en_rev='r'):
        return self.http.post('/programs/p/cues', {
            'cue': cue, 'window': window, 'source': f'audio:{cue}',
            'translations': [
                translation(zh_rev, '中文。', zh_beats, language='zh',
                            source=f'zh-desk:{cue}:{zh_rev}'),
                translation(en_rev, 'English.', en_beats, language='en',
                            source=f'en-desk:{cue}:{en_rev}'),
            ],
        })

    def sign(self, draft, entries, max_downgrades=2, *, status=201):
        return self.http.post(f'/drafts/{draft["draft"]}/bilingual-releases',
                              {'max_downgrades': max_downgrades, 'entries': entries},
                              status=status)

    def make_signed(self, cues, windows=None):
        if windows is None:
            windows = {cue: [2, 14] for cue in cues}
        for cue in cues:
            self.cue_both(cue, windows[cue])
        draft = self.draft(
            [occurrence(number, cue, language='zh') for number, cue in
             zip(('A', 'B', 'C'), cues)],
            languages={'zh': True, 'en': True})
        entries = [bi_entry(number, cue) for number, cue in
                   zip(('A', 'B', 'C'), cues)]
        return draft, self.sign(draft, entries)

    def test_v9_bilingual_release_drives_show_and_excerpt(self):
        draft, signed = self.make_signed(('a', 'b', 'c'))
        self.assertEqual(signed['kind'], 'bilingual')
        # The frozen release reads back through the shared release endpoint.
        read_back = self.http.get(f'/releases/{signed["release"]}')
        self.assertEqual(read_back, signed)
        opened = self.start_show(signed)
        self.assertEqual(opened['next_occurrence'], 'A')
        show_path = f'/shows/{opened["show"]}'
        first = self.advance(opened['show'], 'desk-a', 'A')
        # One actual first execution per group, carrying both adopted source routes.
        self.assertEqual(first['display_seq'], 1)
        self.assertEqual(first['mode'], 'bilingual')
        self.assertEqual(first['languages'], ['zh', 'en'])
        self.assertEqual(len(first['captions']), 2)
        self.assertEqual(
            [c['source']['translation_source'] for c in first['captions']],
            ['zh-desk:a:r', 'en-desk:a:r'])
        second = self.advance(opened['show'], 'desk-b', 'B')
        third = self.advance(opened['show'], 'desk-c', 'C')
        self.assertEqual(third['next_occurrence'], None)
        finish = self.http.post(show_path + '/finish', {}, status=200)
        excerpt = self.http.get(f'/excerpts/{finish["excerpt"]}')
        # The closing entry lists actual language and original translation per row.
        self.assertEqual([row['occurrence'] for row in excerpt['rows']], ['A', 'B', 'C'])
        for row, cue in zip(excerpt['rows'], ('a', 'b', 'c')):
            self.assertEqual(row['mode'], 'bilingual')
            self.assertEqual(
                [c['source']['translation_source'] for c in row['captions']],
                [f'zh-desk:{cue}:r', f'en-desk:{cue}:r'])
        emit_scenario('v9.bilingual_excerpt', {'groups': 3},
                      ['zh', 'en'], excerpt['rows'][0]['languages'],
                      [1, 2, 3], [row['display_seq'] for row in excerpt['rows']],
                      ['show/advance.py', 'close/excerpts.py'],
                      'Each bilingual group forms one display row with both sources.')

    def test_v9_lost_answer_replays_same_group_after_reopen(self):
        _, signed = self.make_signed(('a', 'b'))
        opened = self.start_show(signed)
        path = f'/shows/{opened["show"]}/advance'
        first = self.advance(opened['show'], 'desk-a', 'A')
        # The desk loses the answer; reopening and replaying the same request
        # returns the original signed group instead of re-executing anything.
        self.http.restart()
        replay = self.http.post(path, {'request': 'desk-a', 'expected': 'A'}, status=200)
        self.assertEqual(replay, first)
        facts = self.http.query(
            'SELECT occurrence, display_seq FROM display_facts WHERE show = ? ORDER BY display_seq',
            (opened['show'],))
        self.assertEqual(facts, [('A', 1)])
        # A later translation re-send does not alter the frozen sign-off.
        self.http.post('/programs/p/cues', {
            'cue': 'a', 'window': [2, 14], 'source': 'audio:a',
            'translations': [translation('new', '新译文。', 2, language='zh', source='zh-new:a')]})
        self.assertEqual(self.http.get(f'/releases/{signed["release"]}'), signed)
        second = self.advance(opened['show'], 'desk-b', 'B')
        self.assertEqual(second['captions'][0]['revision'], 'r')
        emit_scenario('v9.reopen_replay', {'request': 'desk-a'}, first, replay,
                      [('A', 1)], facts, ['show/receipts.py', 'show/advance.py'],
                      'The original first execution is replayed verbatim across a restart.')

    def test_v9_mono_group_in_bilingual_release_keeps_one_route(self):
        # Both groups share window [2,7): a bilingual pair reaches 8 (>7);
        # downgrading B to the 2-beat kept zh revision ends it at 7 exactly.
        self.cue_both('line', [2, 7], zh_beats=2, en_beats=3, zh_rev='short')
        draft = self.draft([occurrence('A', 'line', language='zh'),
                            occurrence('B', 'line', language='zh')],
                           languages={'zh': True, 'en': True})
        entries = [bi_entry('A', 'line', zh_rev='short'),
                   bi_entry('B', 'line', zh_rev='short')]
        signed = self.sign(draft, entries, 1)
        self.assertEqual([e['mode'] for e in signed['entries']], ['bilingual', 'monolingual'])
        self.assertEqual(signed['entries'][1]['interval'], [5, 7])
        opened = self.start_show(signed)
        self.advance(opened['show'], 'a', 'A')
        mono = self.advance(opened['show'], 'b', 'B')
        self.assertEqual(mono['languages'], ['zh'])
        self.assertEqual(mono['captions'][0]['source']['translation_source'], 'zh-desk:line:short')
        finish = self.http.post(f'/shows/{opened["show"]}/finish', {}, status=200)
        rows = self.http.get(f'/excerpts/{finish["excerpt"]}')['rows']
        self.assertEqual([r['mode'] for r in rows], ['bilingual', 'monolingual'])
        self.assertEqual(rows[1]['captions'][0]['language'], 'zh')

    def test_v9_empty_bilingual_release_closes_with_zero_rows(self):
        draft = self.draft([], languages={'zh': True, 'en': True})
        signed = self.sign(draft, [], 0)
        self.assertEqual(signed['entries'], [])
        opened = self.start_show(signed)
        self.assertIsNone(opened['next_occurrence'])
        finish = self.http.post(f'/shows/{opened["show"]}/finish', {}, status=200)
        excerpt = self.http.get(f'/excerpts/{finish["excerpt"]}')
        self.assertEqual(excerpt['rows'], [])

    def test_v9_unknown_draft_and_release(self):
        self.assertEqual(
            self.http.post('/drafts/99/bilingual-releases',
                           {'max_downgrades': 0, 'entries': []}, status=404)['error'],
            'unknown_draft')
        self.assertEqual(self.http.get('/releases/99', status=404)['error'], 'unknown_release')

    def test_v9_concurrent_retry_keeps_one_bilingual_first_execution(self):
        _, signed = self.make_signed(('a', 'b'))
        opened = self.start_show(signed)
        show = opened['show']
        barrier = Barrier(2, timeout=5)

        def push():
            barrier.wait()
            return self.advance(show, 'desk-a', 'A')

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(push)
            second = pool.submit(push)
            first_result, replay = first.result(timeout=15), second.result(timeout=15)
        self.assertEqual(first_result, replay)
        self.assertEqual(first_result['mode'], 'bilingual')
        self.assertEqual(
            self.http.query('SELECT COUNT(*) FROM display_facts WHERE show = ?',
                            (show,)),
            [(1,)])
        self.assertEqual(
            self.http.query('SELECT request FROM advance_receipts WHERE show = ?',
                            (show,)),
            [('desk-a',)])
        emit_scenario('v9.concurrent_retry', {'request': 'desk-a'}, 1,
                      first_result['display_seq'], ['zh', 'en'], first_result['languages'],
                      ['show/advance.py', 'show/receipts.py'],
                      'Two desk retries collapse into one bilingual first execution.')

    def test_v9_original_mono_regression_unchanged(self):
        # The historical mono path still issues, plays, replays and closes.
        self.cue_both('line', [2, 8])
        draft = self.draft([occurrence('A'), occurrence('B')])
        release = self.issue(draft)
        self.assertNotIn('kind', release)
        self.assertEqual([e['status'] for e in release['entries']], ['ready', 'ready'])
        opened = self.start_show(release)
        a = self.advance(opened['show'], 'a', 'A')
        self.assertEqual(a['source']['language'], 'zh')
        self.http.restart()
        self.assertEqual(self.advance(opened['show'], 'a', 'A'), a)
        self.advance(opened['show'], 'b', 'B')
        finish = self.http.post(f'/shows/{opened["show"]}/finish', {}, status=200)
        excerpt = self.http.get(f'/excerpts/{finish["excerpt"]}')
        self.assertEqual([row['occurrence'] for row in excerpt['rows']], ['A', 'B'])
        emit_scenario('v9.mono_regression', {'mono': True}, 'ready', a['status'],
                      ['A', 'B'], [row['occurrence'] for row in excerpt['rows']],
                      ['release/issue.py', 'close/finalize.py'],
                      'The original single-language release and excerpt flow is preserved.')
