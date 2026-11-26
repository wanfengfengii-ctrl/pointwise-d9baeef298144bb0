from tests.loopback import ScenarioTest, emit_scenario, occurrence, translation


def bi_entry(number, cue, kept='zh', *, downgradable=True, zh_rev='r', en_rev='r',
             languages=('zh', 'en')):
    refs = [{'program': 'p', 'cue': cue, 'language': language,
             'revision': zh_rev if language == 'zh' else en_rev} for language in languages]
    return {'occurrence': number, 'kept_language': kept, 'downgradable': downgradable,
            'translations': refs}


def bi_draft(occurrences):
    return [occurrence(number, cue, language='zh') for number, cue in occurrences]


class BilingualPlanningTests(ScenarioTest):
    def cue_both(self, cue, window, *, zh_beats=3, en_beats=3,
                 zh_rev='r', en_rev='r', zh_text='中文。', en_text='English.'):
        return self.http.post(f'/programs/p/cues', {
            'cue': cue, 'window': window, 'source': f'audio:{cue}',
            'translations': [
                translation(zh_rev, zh_text, zh_beats, language='zh',
                            source=f'zh-desk:{cue}:{zh_rev}'),
                translation(en_rev, en_text, en_beats, language='en',
                            source=f'en-desk:{cue}:{en_rev}'),
            ],
        })

    def sign(self, draft, entries, max_downgrades, *, status=201):
        return self.http.post(f'/drafts/{draft["draft"]}/bilingual-releases',
                              {'max_downgrades': max_downgrades, 'entries': entries},
                              status=status)

    def make_draft(self, pairs):
        occurrences = [occurrence(number, cue, language='zh') for number, cue in pairs]
        return self.draft(occurrences, languages={'zh': True, 'en': True})

    def test_v9_all_bilingual_uses_longer_reading_beats(self):
        self.cue_both('line', [2, 12], zh_beats=3, en_beats=5)
        draft = self.make_draft([('A', 'line'), ('B', 'line')])
        signed = self.sign(draft, [bi_entry('A', 'line'), bi_entry('B', 'line')], 0)
        self.assertEqual(signed['kind'], 'bilingual')
        self.assertEqual(signed['downgrades_used'], 0)
        entries = signed['entries']
        # Bilingual occupies the longer of the two reading durations (5 beats).
        self.assertEqual([(e['mode'], e['interval'], e['reading_beats']) for e in entries],
                         [('bilingual', [2, 7], 5), ('bilingual', [7, 12], 5)])
        for entry in entries:
            self.assertEqual(entry['languages'], ['zh', 'en'])
            self.assertEqual([c['language'] for c in entry['captions']], ['zh', 'en'])
            sources = {c['language']: c['source']['translation_source'] for c in entry['captions']}
            self.assertEqual(sources, {'zh': 'zh-desk:line:r', 'en': 'en-desk:line:r'})
        emit_scenario('v9.bilingual_longer_beats', {'zh': 3, 'en': 5},
                      5, entries[0]['reading_beats'], [[2, 7], [7, 12]],
                      [e['interval'] for e in entries],
                      ['bilingual/plan.py', 'bilingual/issue.py'],
                      'The group takes max(3, 5) beats and the second starts at the first end.')

    def test_v9_three_tight_groups_downgrade_pushed_late(self):
        # The touring scenario: three adjacent groups share window [2,10).
        # Bilingual takes 3 beats (max of zh/en); a downgraded group keeps only
        # the short 2-beat zh revision. All bilingual ends the last group at 11.
        for cue in ('a', 'b', 'c'):
            self.cue_both(cue, [2, 10], zh_beats=2, en_beats=3,
                          zh_rev='short', en_rev='r')
        draft = self.make_draft([('1', 'a'), ('2', 'b'), ('3', 'c')])
        entries = [bi_entry('1', 'a', zh_rev='short'),
                   bi_entry('2', 'b', zh_rev='short'),
                   bi_entry('3', 'c', zh_rev='short')]
        blocked = self.sign(draft, entries, 0, status=409)
        self.assertEqual(blocked['error'], 'bilingual_plan_blocked')
        self.assertEqual(blocked['diagnostics'][0]['code'], 'downgrade_quota')
        self.assertEqual(blocked['diagnostics'][0]['required_downgrades'], 1)
        signed = self.sign(draft, entries, 1)
        modes = [(e['occurrence'], e['mode'], e['interval']) for e in signed['entries']]
        # Earlier entries keep bilingual; the single downgrade lands on the latest group.
        self.assertEqual(modes, [
            ('1', 'bilingual', [2, 5]), ('2', 'bilingual', [5, 8]),
            ('3', 'monolingual', [8, 10]),
        ])
        self.assertEqual(signed['downgrades_used'], 1)
        mono = signed['entries'][2]
        self.assertEqual(mono['languages'], ['zh'])
        self.assertEqual(mono['kept_language'], 'zh')
        emit_scenario('v9.tight_three', {'quota': 1},
                      [('3', 'monolingual')],
                      [(e['occurrence'], e['mode']) for e in signed['entries'] if e['mode'] == 'monolingual'],
                      [[2, 5], [5, 8], [8, 10]],
                      [e['interval'] for e in signed['entries']],
                      ['bilingual/plan.py'],
                      'Maximize bilingual count first; ties keep earlier groups bilingual.')

    def test_v9_forced_bilingual_can_make_sign_off_impossible(self):
        # Bilingual group needs max(6, 2) = 6 beats but window [2,7) holds five.
        # A downgrade would keep only the 2-beat en revision, but it is forbidden.
        self.cue_both('line', [2, 7], zh_beats=6, en_beats=2)
        draft = self.make_draft([('A', 'line')])
        forced = [bi_entry('A', 'line', kept='en', downgradable=False)]
        blocked = self.sign(draft, forced, 1, status=409)
        diagnostic = blocked['diagnostics'][0]
        self.assertEqual(diagnostic['code'], 'bilingual_required')
        self.assertEqual(diagnostic['occurrence'], 'A')
        self.assertEqual(diagnostic['window'], [2, 7])
        # The same group signs once downgrade is permitted, keeping only en (2 beats).
        allowed = self.sign(draft, [bi_entry('A', 'line', kept='en', downgradable=True)], 1)
        self.assertEqual(allowed['entries'][0]['mode'], 'monolingual')
        self.assertEqual(allowed['entries'][0]['interval'], [2, 4])
        self.assertEqual(allowed['entries'][0]['reading_beats'], 2)
        self.assertEqual(allowed['entries'][0]['captions'][0]['language'], 'en')

    def test_v9_outside_window_reports_best_interval(self):
        # Even the short kept-language revision overflows the window.
        self.cue_both('line', [2, 5], zh_beats=4, en_beats=4)
        draft = self.make_draft([('A', 'line')])
        blocked = self.sign(draft, [bi_entry('A', 'line', downgradable=True)], 0, status=409)
        diagnostic = blocked['diagnostics'][0]
        self.assertEqual(diagnostic['code'], 'outside_window')
        self.assertEqual(diagnostic['interval'], [2, 6])

    def test_v9_downgrade_quota_diagnostic(self):
        # Two groups in window [2,8): bilingual 4 beats each; mono zh 2 beats.
        # Bilingual pair would need [2,6),[6,10); one downgrade makes it fit at [6,8).
        self.cue_both('s', [2, 8], zh_beats=2, en_beats=4, zh_rev='short')
        draft = self.make_draft([('X', 's'), ('Y', 's')])
        entries = [bi_entry('X', 's', zh_rev='short'), bi_entry('Y', 's', zh_rev='short')]
        blocked = self.sign(draft, entries, 0, status=409)
        self.assertEqual(blocked['diagnostics'][0]['code'], 'downgrade_quota')
        self.assertEqual(blocked['diagnostics'][0]['required_downgrades'], 1)
        self.assertEqual(blocked['max_downgrades'], 0)
        signed = self.sign(draft, entries, 1)
        self.assertEqual([e['mode'] for e in signed['entries']], ['bilingual', 'monolingual'])

    def test_v9_entry_count_and_language_validation(self):
        self.cue_both('line', [2, 12])
        draft = self.make_draft([('A', 'line'), ('B', 'line')])
        # Wrong number of entries.
        reply = self.sign(draft, [bi_entry('A', 'line')], 1, status=422)
        self.assertEqual(reply['error'], 'invalid_input')
        # Occurrence order must match the draft.
        reply = self.sign(draft, [bi_entry('B', 'line'), bi_entry('A', 'line')], 1, status=422)
        self.assertEqual(reply['error'], 'invalid_input')
        # Repeated language in the fixed pair.
        bad = {'occurrence': 'A', 'kept_language': 'zh', 'downgradable': True,
               'translations': [
                   {'program': 'p', 'cue': 'line', 'language': 'zh', 'revision': 'r'},
                   {'program': 'p', 'cue': 'line', 'language': 'zh', 'revision': 'r'}]}
        reply = self.sign(draft, [bad, bi_entry('B', 'line')], 1, status=422)
        self.assertEqual(reply['error'], 'invalid_input')
        # kept_language must be one of the pair's languages.
        bad_kept = {'occurrence': 'A', 'kept_language': 'fr', 'downgradable': True,
                    'translations': [
                        {'program': 'p', 'cue': 'line', 'language': 'zh', 'revision': 'r'},
                        {'program': 'p', 'cue': 'line', 'language': 'en', 'revision': 'r'}]}
        reply = self.sign(draft, [bad_kept, bi_entry('B', 'line')], 1, status=422)
        self.assertEqual(reply['error'], 'invalid_input')

    def test_v9_unknown_revision_and_blank_text_are_input_errors(self):
        self.cue_both('line', [2, 12], en_rev='r')
        draft = self.make_draft([('A', 'line')])
        missing = {'occurrence': 'A', 'kept_language': 'zh', 'downgradable': True,
                   'translations': [
                       {'program': 'p', 'cue': 'line', 'language': 'zh', 'revision': 'r'},
                       {'program': 'p', 'cue': 'line', 'language': 'en', 'revision': 'ghost'}]}
        self.assertEqual(self.sign(draft, [missing], 1, status=422)['error'], 'invalid_input')
        # Register a blank-text revision: cannot be adopted as a fixed caption.
        self.http.post('/programs/p/cues', {
            'cue': 'blank', 'window': [2, 12], 'source': 'audio:blank',
            'translations': [
                translation('r', '中文。', 3, language='zh', source='zh:blank'),
                translation('r', '   ', None, language='en', source='en:blank'),
            ]})
        draft_b = self.make_draft([('B', 'blank')])
        self.assertEqual(
            self.sign(draft_b, [bi_entry('B', 'blank')], 1, status=422)['error'], 'invalid_input')

    def test_v9_max_downgrades_validation(self):
        self.cue_both('line', [2, 12])
        draft = self.make_draft([('A', 'line')])
        for bad in (-1, '1', 1.0, False, None):
            reply = self.http.post(f'/drafts/{draft["draft"]}/bilingual-releases',
                                   {'max_downgrades': bad, 'entries': [bi_entry('A', 'line')]},
                                   status=422)
            self.assertEqual(reply['error'], 'invalid_input')
