from tests.loopback import ScenarioTest, emit_scenario, load_sample, occurrence, schedule, translation


class PrepareTests(ScenarioTest):
    def test_v1_same_text_retains_occurrences(self):
        registered = self.cue()
        self.assertEqual(registered, {'program': 'p', 'cue': 'line', 'translations': [
            {'language': 'zh', 'revision': 'r'}
        ]})
        draft = self.draft([occurrence('A'), occurrence('B')])
        preview = self.preview(draft)
        planned = schedule(preview['entries'])
        expected = [['A', 'ready', [2, 5]], ['B', 'ready', [5, 8]]]
        self.assertEqual(draft['occurrences'], ['A', 'B'])
        self.assertEqual(planned, expected)
        self.assertTrue(preview['publishable'])
        self.assertEqual(preview['entries'][0]['text'], preview['entries'][1]['text'])
        self.assertEqual(preview['entries'][0]['source'], preview['entries'][1]['source'])
        emit_scenario('v1', {'window': [2, 8], 'beats': 3, 'occurrences': ['A', 'B']},
                      ['A', 'B'], draft['occurrences'], expected, planned,
                      ['draft/sequence.py', 'draft/revisions.py', 'timing/layout.py'],
                      'Two appearances share a revision; successive sums are 2+3 and 5+3.')

    def test_v1_invalid_window(self):
        for window in ([5, 5], [6, 5], [False, 5], [2.0, 5], [2]):
            with self.subTest(window=window):
                result = self.cue(window=window, status=422)
                self.assertEqual(result['error'], 'invalid_input')
                self.assertEqual(self.http.query('SELECT cue FROM cues'), [])
                self.assertEqual(self.http.query('SELECT revision FROM translations'), [])
        self.assertEqual(self.cue()['cue'], 'line')

    def test_v1_unknown_program(self):
        self.assertEqual(self.cue(program='missing', status=404)['error'], 'unknown_program')
        self.assertEqual(self.http.query('SELECT cue FROM cues'), [])
        self.assertEqual(self.http.query('SELECT revision FROM translations'), [])

    def test_v1_unknown_draft(self):
        self.cue()
        draft = self.draft([occurrence('A'), occurrence('B')])
        self.assertEqual(self.preview(draft)['draft'], draft['draft'])
        result = self.http.get(f'/drafts/{draft["draft"] + 1}/preview', status=404)
        self.assertEqual(result['error'], 'unknown_draft')

    def test_v1_duplicate_occurrence(self):
        self.cue()
        draft = self.draft([occurrence('A'), occurrence('B')])
        self.assertEqual(draft['occurrences'], ['A', 'B'])
        rejected = self.draft([occurrence('A'), occurrence('A')], status=422)
        self.assertEqual(rejected['error'], 'invalid_input')
        self.assertEqual(self.http.query('SELECT draft FROM drafts'), [(draft['draft'],)])
        self.assertEqual(self.http.query('SELECT occurrence FROM draft_occurrences ORDER BY position'),
                         [('A',), ('B',)])

    def test_v2_foreign_program_with_identical_keys(self):
        self.cue(program='p', revisions=[translation(text='本站译句')])
        self.cue(program='q', revisions=[translation(text='异站译句')])
        submitted = [occurrence('A', program='q')]
        reply = self.draft(submitted, status=422)
        self.assertEqual(reply['error'], 'invalid_input')
        count = self.http.query('SELECT COUNT(*) FROM drafts')[0][0]
        self.assertEqual(count, 0)
        self.assertEqual(self.http.query('SELECT occurrence FROM draft_occurrences'), [])
        emit_scenario('v2', {'program': 'p', 'occurrences': submitted}, 'invalid_input',
                      reply['error'], 0, count, ['draft/references.py', 'draft/revisions.py'],
                      'The explicit q ownership conflicts with the draft program p despite matching local keys.')

    def test_conflicting_revision_rolls_back_entire_registration(self):
        self.cue()
        reply = self.cue(revisions=[translation('append'), translation(text='不同正文')], status=409)
        self.assertEqual(reply['error'], 'translation_conflict')
        self.assertEqual(self.http.query('SELECT revision, text FROM translations'),
                         [('r', '潮水漫过码头。')])
        self.assertEqual(self.cue(revisions=[translation('append')])['translations'],
                         [{'language': 'zh', 'revision': 'append'}])


class SeedTests(ScenarioTest):
    seed = {'programs': [{'program': 'tides', 'title': '本地节目'}]}

    def test_v1_seed_preserves_edits(self):
        registration = {
            'cue': 'pier', 'window': [2, 8], 'source': 'local-audio#pier',
            'translations': [translation('morning', '现场复核潮水。', 2, source='local:pier'),
                             translation('local-extra', '巡展复述。', 1, source='local:extra')],
        }
        self.http.post('/programs/tides/cues', registration)
        full = load_sample('catalog.json')
        self.http.restart(full)
        counts = '''
            SELECT (SELECT COUNT(*) FROM programs), (SELECT COUNT(*) FROM cues),
                   (SELECT COUNT(*) FROM translations)
        '''
        first_counts = self.http.query(counts)
        keys = 'SELECT cue, language, revision FROM translations ORDER BY cue, language, revision'
        first_keys = self.http.query(keys)
        self.http.restart(full)
        self.assertEqual(first_counts, [(1, 3, 6)])
        self.assertEqual(self.http.query(counts), first_counts)
        self.assertEqual(self.http.query(keys), first_keys)
        self.assertEqual(first_keys, [('aside', 'en', 'omitted'), ('bell', 'en', 'morning'),
                                      ('bell', 'zh', 'morning'), ('pier', 'en', 'morning'),
                                      ('pier', 'zh', 'local-extra'), ('pier', 'zh', 'morning')])
        self.assertEqual(self.http.query('SELECT title FROM programs'), [('本地节目',)])
        self.assertEqual(self.http.query("SELECT source FROM cues WHERE cue = 'pier'"),
                         [('local-audio#pier',)])
        draft = self.draft([occurrence('A', 'pier', revision='morning', program='tides'),
                            occurrence('B', 'pier', revision='morning', program='tides'),
                            occurrence('E', 'pier', revision='local-extra', program='tides')],
                           program='tides')
        preview = self.preview(draft)
        self.assertTrue(preview['publishable'])
        texts = [item['text'] for item in preview['entries']]
        self.assertEqual(texts, ['现场复核潮水。', '现场复核潮水。', '巡展复述。'])
        expected = [['A', 'ready', [2, 4]], ['B', 'ready', [4, 6]], ['E', 'ready', [6, 7]]]
        planned = schedule(preview['entries'])
        self.assertEqual(planned, expected)
        emit_scenario('v1.seed_preserves_edits', {'manual_cue': registration, 'imports': 2},
                      [1, 3, 6], list(first_counts[0]), expected, planned,
                      ['catalog/seed.py', 'catalog/translations.py', 'timing/layout.py'],
                      'One program, three cues and six distinct revision keys; manual beats are 2, 2 and 1.')

    def test_invalid_seed_rolls_back_batch(self):
        bad_seed = {'programs': [{'program': 'extra', 'title': '误写批次', 'cues': [
            {'cue': 'bad', 'window': [5, 5], 'source': 'bad-audio'}
        ]}]}
        with self.assertRaisesRegex(ValueError, 'window'):
            self.http.restart(bad_seed)
        self.http.start()
        self.assertEqual(self.http.query('SELECT program FROM programs'), [('tides',)])
        self.assertEqual(self.http.query('SELECT cue FROM cues'), [])
