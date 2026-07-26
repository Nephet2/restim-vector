from pathlib import Path

from restim_vector.hwl_curation import HwlCurationRequest, challenge_score, select_candidates
from restim_vector.hwl_library import HwlLibraryIndex
from restim_vector.app import HOWL_ADAPTER_HTML, DISPLAY_VERSION


def _record(record_id, title, duration, variability='moderate', high=0.2, transition=0.02, mean=0.4, **flags):
    return {
        'record_id': record_id, 'title': title, 'present': True, 'excluded': False,
        'favourite': False, 'analysis_status': 'analysed', 'curation_selected_count': 0,
        'profile': {
            'duration_seconds': duration, 'variability': variability,
            'high_amplitude_fraction': high, 'transition_density': transition,
            'amplitude_a': {'mean': mean}, 'amplitude_b': {'mean': mean},
        }, **flags,
    }


def test_challenge_score_is_bounded_and_factual():
    low = challenge_score(_record('a','A',1200, variability='low', high=0, transition=0, mean=0.1)['profile'])
    high = challenge_score(_record('b','B',1200, variability='high', high=0.8, transition=0.08, mean=0.8)['profile'])
    assert 0 <= low < high <= 1


def test_curation_filters_excluded_missing_unanalysed_and_duration():
    records = [
        _record('good','Good',1800, favourite=True),
        _record('short','Short',120),
        _record('excluded','Excluded',1800, excluded=True),
        _record('missing','Missing',1800, present=False),
        _record('raw','Raw',1800, analysis_status='not analysed', profile=None),
    ]
    result = select_candidates(records, HwlCurationRequest(10, 60, 'balanced', 'balanced', True))
    assert [x.record_id for x in result] == ['good']
    assert 'marked favourite' in result[0].reasons


def test_novel_preference_rewards_unselected_files():
    fresh = _record('fresh','Fresh',1800)
    used = _record('used','Used',1800, curation_selected_count=4)
    result = select_candidates([used, fresh], HwlCurationRequest(0, 60, 'balanced', 'novel', False))
    assert result[0].record_id == 'fresh'


def test_library_marks_curated_selection_and_persists(tmp_path: Path):
    index = HwlLibraryIndex(tmp_path / 'index.json')
    index.records['x'] = _record('x','Choice',1800)
    updated = index.mark_curated_selection('x', {'challenge': 'balanced'})
    assert updated['curation_selected_count'] == 1
    loaded = HwlLibraryIndex(tmp_path / 'index.json')
    assert loaded.records['x']['curation_selected_count'] == 1
    assert loaded.curation_history[-1]['title'] == 'Choice'


def test_step18a8_ui_and_version_are_present():
    assert 'Step 18A8 Curated Challenge Sessions' in DISPLAY_VERSION
    assert 'Challenge session preview' in HOWL_ADAPTER_HTML
    assert '/api/hwl-library/curate' in HOWL_ADAPTER_HTML
    assert '/api/howl/hwl/curated-load' in HOWL_ADAPTER_HTML
    assert 'Nothing has been loaded or played' in HOWL_ADAPTER_HTML
