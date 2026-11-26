from tests.loopback import ScenarioTest, emit_scenario, occurrence, schedule, translation


class PublicationTests(ScenarioTest):
    def test_v3_exact_window(self):
        self.cue(window=[2, 5])
        draft = self.draft([occurrence('A')])
        preview = self.preview(draft)
        release = self.issue(draft)
        expected = [['A', 'ready', [2, 5]]]
        self.assertTrue(preview['publishable'])
        self.assertEqual(preview['diagnostics'], [])
        self.assertEqual(schedule(preview['entries']), expected)
        self.assertEqual(schedule(release['entries']), expected)
        self.assertEqual(release['entries'][0]['window'], [2, 5])
        self.assertEqual(self.http.get(f'/releases/{release["release"]}'), release)
        emit_scenario('v3', {'window': [2, 5], 'beats': 3}, expected, schedule(preview['entries']),
                      expected, schedule(release['entries']),
                      ['timing/windows.py', 'timing/layout.py', 'release/issue.py'],
                      'End 2+3 equals the exclusive boundary, so the occupied beats are 2, 3 and 4.')

    def test_v3_optional_blank(self):
        self.cue()
        self.cue('aside', [10, 11], revisions=[translation(text=' \t ', beats=None, language='en')])
        draft = self.draft([occurrence('A'), occurrence('O', 'aside', language='en'), occurrence('B')],
                           languages={'zh': True, 'en': False})
        expected = [['A', 'ready', [2, 5]], ['O', 'skipped', None], ['B', 'ready', [5, 8]]]
        preview = self.preview(draft)
        self.assertEqual(schedule(preview['entries']), expected)
        self.assertEqual(preview['diagnostics'], [])
        release = self.issue(draft)
        self.assertEqual(schedule(release['entries']), expected)
        self.assertEqual(release['entries'][1]['source'], {
            'program': 'p', 'cue': 'aside', 'language': 'en', 'revision': 'r',
            'cue_source': 'audio:aside', 'translation_source': 'en-desk:r',
        })
        self.assertEqual(release['entries'][1]['window'], [10, 11])

    def test_v4_single_overrun(self):
        self.cue(window=[2, 5], revisions=[translation(beats=4)])
        draft = self.draft([occurrence('A')])
        preview = self.preview(draft)
        expected = [{'occurrence': 'A', 'code': 'outside_window', 'window': [2, 5], 'interval': [2, 6]}]
        self.assertFalse(preview['publishable'])
        self.assertEqual(preview['diagnostics'], expected)
        rejected = self.issue(draft, status=409)
        self.assertEqual(rejected['error'], 'publication_blocked')
        self.assertEqual(rejected['preview'], preview)
        self.assert_no_release()
        emit_scenario('v4', {'window': [2, 5], 'beats': 4}, expected, preview['diagnostics'],
                      'publication_blocked', rejected['error'],
                      ['timing/layout.py', 'timing/diagnostics.py', 'release/issue.py'],
                      'The four-beat reading ends at 6, one beat after the window closes.')

    def test_v4_ordered_overlap(self):
        self.cue(window=[2, 7], revisions=[translation(), translation('second', '回响越过港口。')])
        draft = self.draft([occurrence('A'), occurrence('B', revision='second')])
        preview = self.preview(draft)
        self.assertEqual(schedule(preview['entries']), [['A', 'ready', [2, 5]], ['B', 'blocked', [5, 8]]])
        self.assertEqual(preview['diagnostics'], [
            {'occurrence': 'B', 'code': 'outside_window', 'window': [2, 7], 'interval': [5, 8]}
        ])
        self.assertEqual(self.issue(draft, status=409)['preview'], preview)
        self.assert_no_release()

    def test_blocked_candidate_still_advances_the_beat_boundary(self):
        self.cue('short', [2, 5], revisions=[translation(beats=4)])
        self.cue('wide', [3, 10], revisions=[translation(beats=2)])
        draft = self.draft([occurrence('A', 'short'), occurrence('M', 'missing', revision=None),
                            occurrence('C', 'wide')])
        preview = self.preview(draft)
        self.assertEqual(schedule(preview['entries']), [['A', 'blocked', [2, 6]],
                         ['M', 'blocked', None], ['C', 'ready', [6, 8]]])
        self.assertEqual([item['code'] for item in preview['diagnostics']], ['outside_window', 'unknown_cue'])

    def test_v4_required_translation(self):
        self.cue()
        self.cue('blank', [5, 8], revisions=[translation(text='  ', beats=None)])
        draft = self.draft([occurrence('A'), occurrence('B', 'blank')])
        trial = self.preview(draft)
        self.assertEqual(schedule(trial['entries']), [['A', 'ready', [2, 5]], ['B', 'blocked', None]])
        self.assertEqual(trial['diagnostics'], [
            {'occurrence': 'B', 'code': 'required_translation', 'window': [5, 8], 'interval': None}
        ])
        self.assertEqual(self.issue(draft, status=409)['preview'], trial)
        self.assert_no_release()

    def test_v4_translation_pair(self):
        self.cue()
        self.cue('other', revisions=[translation(source='other-zh')])
        for bad in (occurrence('B', reference_cue='other'),
                    occurrence('B', language='en', reference_language='zh')):
            with self.subTest(bad=bad):
                draft = self.draft([occurrence('A'), bad], languages={'zh': True, 'en': False})
                trial = self.preview(draft)
                self.assertEqual([(item['occurrence'], item['code']) for item in trial['diagnostics']],
                                 [('B', 'translation_mismatch')])
                self.assertEqual(self.issue(draft, status=409)['preview'], trial)
                self.assert_no_release()

    def test_explicit_missing_optional_revision_is_an_error(self):
        self.cue(revisions=[])
        draft = self.draft([occurrence('O', language='en')], languages={'en': False})
        preview = self.preview(draft)
        self.assertEqual(schedule(preview['entries']), [['O', 'blocked', None]])
        self.assertEqual(preview['diagnostics'][0]['code'], 'unknown_translation')
        self.issue(draft, status=409)
        self.assert_no_release()

    def test_v4_invalid_beats(self):
        malformed = [translation(str(index), beats=beats)
                     for index, beats in enumerate([None, False, 0, -2, 1.5, 3.0, '3'])]
        missing = translation('missing')
        del missing['reading_beats']
        malformed.append(missing)
        self.cue(revisions=malformed)
        for item in malformed:
            with self.subTest(revision=item['revision']):
                draft = self.draft([occurrence('A', revision=item['revision'])])
                preview = self.preview(draft)
                self.assertEqual(preview['diagnostics'], [
                    {'occurrence': 'A', 'code': 'invalid_reading_beats', 'window': [2, 8], 'interval': None}
                ])
                self.assertEqual(self.issue(draft, status=409)['preview'], preview)
                self.assert_no_release()

    def test_v5_frozen_release(self):
        self.cue()
        draft = self.draft([occurrence('A'), occurrence('B')])
        release = self.issue(draft)
        self.cue(revisions=[translation('next', '港灯在潮水上闪烁。', 2)])
        amended = self.draft([occurrence('B', revision='next'), occurrence('A')])
        replacement = self.issue(amended)
        self.assertNotEqual(replacement['release'], release['release'])
        self.assertEqual(schedule(replacement['entries']), [['B', 'ready', [2, 4]], ['A', 'ready', [4, 7]]])
        self.http.restart()
        old = self.http.get(f'/releases/{release["release"]}')
        self.assertEqual(old, release)
        self.assertEqual(old['draft'], draft['draft'])
        self.assertEqual(old['entries'][1]['text'], '潮水漫过码头。')
        self.assertEqual(old['entries'][1]['source']['revision'], 'r')
        expected = [['A', 'ready', [2, 5]], ['B', 'ready', [5, 8]]]
        self.assertEqual(schedule(old['entries']), expected)
        opened = self.start_show(release)
        self.assertEqual(opened['release'], release['release'])
        self.assertEqual(opened['next_occurrence'], 'A')
        shown = self.advance(opened['show'], 'opening', 'A')
        self.assertEqual(shown['source'], old['entries'][0]['source'])
        emit_scenario('v5', {'old_draft': draft, 'new_draft': amended}, expected, schedule(old['entries']),
                      'A', opened['next_occurrence'],
                      ['release/repository.py', 'release/lookup.py', 'show/session.py'],
                      'The original two three-beat appearances stay in A,B order after a separate B,A release.')

    def test_v5_unknown_release(self):
        self.assertEqual(self.http.get('/releases/99', status=404)['error'], 'unknown_release')
        self.assertEqual(self.start_show({'release': 99}, status=404)['error'], 'unknown_release')
        self.assertEqual(self.http.query('SELECT show FROM shows'), [])
