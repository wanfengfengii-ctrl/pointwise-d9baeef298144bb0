import time

from tests.loopback import ScenarioTest, emit_scenario, occurrence, translation
from tests.test_bilingual import bi_entry


class BilingualPerformanceTests(ScenarioTest):
    def test_v9_one_hundred_entries_with_billion_beat_windows(self):
        # Every group has its own wide window far into the beat axis. The DP
        # must decide modes from beat arithmetic alone, never scanning beats or
        # enumerating the 2**100 bilingual subsets.
        n = 100
        base = 10 ** 9
        for index in range(n):
            start = base + 10 * index
            self.http.post('/programs/p/cues', {
                'cue': f'cue{index}', 'window': [start, start + 8],
                'source': f'audio:cue{index}',
                'translations': [
                    translation('r', f'中{index}', 3, language='zh',
                                source=f'zh:cue{index}'),
                    translation('r', f'en{index}', 5, language='en',
                                source=f'en:cue{index}'),
                ],
            })
        occurrences = [occurrence(str(index), f'cue{index}', language='zh')
                       for index in range(n)]
        draft = self.draft(occurrences, languages={'zh': True, 'en': True})
        entries = [bi_entry(str(index), f'cue{index}') for index in range(n)]
        started = time.perf_counter()
        signed = self.http.post(f'/drafts/{draft["draft"]}/bilingual-releases',
                                {'max_downgrades': 0, 'entries': entries})
        elapsed = time.perf_counter() - started
        self.assertEqual(len(signed['entries']), n)
        self.assertTrue(all(e['mode'] == 'bilingual' for e in signed['entries']))
        # Bilingual beats = max(3, 5) = 5; first group starts at its window start.
        self.assertEqual(signed['entries'][0]['interval'], [base, base + 5])
        self.assertEqual(signed['entries'][-1]['interval'],
                         [base + 10 * (n - 1), base + 10 * (n - 1) + 5])
        self.assertLess(elapsed, 2.0)
        emit_scenario('v9.scale_100', {'entries': n, 'base_beat': base}, n,
                      len(signed['entries']), 'bilingual',
                      signed['entries'][0]['mode'],
                      ['bilingual/plan.py'],
                      '100 groups on billion-beat windows resolve via O(n^2) DP, not beat search.')

    def test_v9_quota_sweep_keeps_earliest_bilingual(self):
        # Twenty groups sharing one long window: bilingual 3 beats, mono zh 1 beat.
        n = 20
        self.http.post('/programs/p/cues', {
            'cue': 'shared', 'window': [0, 1000],
            'source': 'audio:shared',
            'translations': [
                translation('r', '中', 1, language='zh', source='zh:shared'),
                translation('r', 'en', 3, language='en', source='en:shared'),
            ],
        })
        occurrences = [occurrence(str(i), 'shared', language='zh') for i in range(n)]
        draft = self.draft(occurrences, languages={'zh': True, 'en': True})
        entries = [bi_entry(str(i), 'shared') for i in range(n)]
        downgraded = []
        for quota in (0, 1, 5, 20):
            signed = self.http.post(f'/drafts/{draft["draft"]}/bilingual-releases',
                                    {'max_downgrades': quota, 'entries': entries})
            modes = [e['mode'] for e in signed['entries']]
            downgraded = [i for i, mode in enumerate(modes) if mode == 'monolingual']
            # Downgrades always occupy the latest positions (earlier stay bilingual).
            self.assertEqual(downgraded, list(range(n - len(downgraded), n)))
            self.assertLessEqual(len(downgraded), min(quota, n))
        emit_scenario('v9.quota_sweep', {'groups': n}, 'latest positions',
                      downgraded, 20, len(modes), ['bilingual/plan.py'],
                      'Lexicographic preference keeps earlier groups bilingual at every quota.')
