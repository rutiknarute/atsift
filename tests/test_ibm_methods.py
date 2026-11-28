"""Alternative IBM transports, independent coverage, and fallback selection."""
from contextlib import contextmanager
from copy import deepcopy

import pytest

from scanner.ats import ibm, ibm_methods as methods
from scanner.http import BoardUnavailable, ScanCancelled
from test_ibm import COMPANY, bulk, reconcile


def replies(monkeypatch, responses):
    calls = []
    responses = iter(responses)
    def fetch(url, **kw):
        calls.append((url, kw))
        return next(responses)
    monkeypatch.setattr(ibm, 'fetch_json', fetch)
    return calls


def test_v2_only_never_needs_bulk_endpoint(monkeypatch):
    calls = replies(monkeypatch, [reconcile([1, 2], 3), reconcile([3]), reconcile()])
    jobs, coverage = ibm.read_board({**COMPANY, 'ibm_method': 'v2'})
    assert len(jobs) == 3 and coverage['remaining'] == 0
    assert coverage['initial_total'] == 3 and coverage['api_requests'] == 3
    assert {c[0] for c in calls} == {ibm.SEARCH_API}
    assert calls[0][1]['json_body']['query'] == {'bool': {'must': []}}
    assert len(calls[2][1]['json_body']['query']['bool']['must_not'][0]['ids']['values']) == 3
    assert all(j['scan_method'] == 'v2' and j['uid'].startswith('ibm:ibm:') for j in jobs)


def test_v1_only_uses_overlap_and_count_probe(monkeypatch):
    monkeypatch.setattr(methods, 'V1_OVERLAP', 1)
    calls = replies(monkeypatch, [bulk([1, 2, 3], 5), bulk([3, 4, 5], 5, 2), bulk([1], 5)])
    jobs, coverage = ibm.read_board({**COMPANY, 'ibm_method': 'v1'})
    assert len(jobs) == 5 and coverage['count_checked'] is True
    assert {c[0] for c in calls} == {ibm.BASE}
    assert [c[1]['params']['fr'] for c in calls] == [0, 2, 0]
    assert calls[-1][1]['params']['nr'] == 1


def test_v1_never_returns_success_when_ids_do_not_cover_count(monkeypatch):
    monkeypatch.setattr(methods, 'V1_MAX_PASSES', 1)
    replies(monkeypatch, [bulk([1, 1], 2), bulk([1], 2)])
    with pytest.raises(BoardUnavailable, match='unique document count'):
        ibm.read_board({**COMPANY, 'ibm_method': 'v1'})


def test_v1_retries_incomplete_sweep(monkeypatch):
    replies(monkeypatch, [bulk([1, 1], 2), bulk([1], 2), bulk([1, 2], 2), bulk([1], 2)])
    jobs, coverage = ibm.read_board({**COMPANY, 'ibm_method': 'v1'})
    assert len(jobs) == 2 and coverage['overlap_passes'] == 2


def facet():
    result = reconcile([1], 3)
    result['aggregations'] = {'countries': {'buckets': [{'key': 'United States', 'doc_count': 2}],
        'doc_count_error_upper_bound': 0, 'sum_other_doc_count': 0}}
    return result


def test_country_scan_includes_uncategorized_jobs_and_global_zero_check(monkeypatch):
    calls = replies(monkeypatch, [facet(), reconcile([1, 2]), reconcile(), reconcile([3]), reconcile()])
    jobs, coverage = ibm.read_board({**COMPANY, 'ibm_method': 'countries'})
    assert len(jobs) == 3 and coverage['country_partitions'] == 1
    assert calls[1][1]['json_body']['query']['bool']['must'] == [{'term': {'field_keyword_05': 'United States'}}]
    assert calls[-1][1]['json_body']['query']['bool']['must'] == []


def test_truncated_facets_cannot_claim_coverage(monkeypatch):
    response = facet()
    response['aggregations']['countries']['sum_other_doc_count'] = 1
    replies(monkeypatch, [response])
    with pytest.raises(BoardUnavailable, match='facets are incomplete'):
        ibm.read_board({**COMPANY, 'ibm_method': 'countries'})


@pytest.mark.parametrize('bad', [
    {'timed_out': True}, {'_shards': {'failed': 1}},
    {'hits': {'total': {'value': 10000, 'relation': 'gte'}, 'hits': []}},
])
def test_v2_incomplete_response_never_succeeds(monkeypatch, bad):
    response = {**reconcile([1]), **bad}
    replies(monkeypatch, [response])
    with pytest.raises(BoardUnavailable):
        ibm.read_board({**COMPANY, 'ibm_method': 'v2'})


def test_browser_retrieval_uses_browser_transport_and_closes_it(monkeypatch):
    calls, closed = [], []
    responses = iter([reconcile([1]), reconcile()])
    @contextmanager
    def browser():
        try:
            def request(url, **kw):
                calls.append(url)
                return next(responses)
            yield request
        finally:
            closed.append(True)
    monkeypatch.setattr(methods, '_browser_request', browser)
    monkeypatch.setattr(ibm, 'fetch_json', lambda *a, **kw: pytest.fail('browser mode called direct HTTP'))
    jobs, coverage = ibm.read_board({**COMPANY, 'ibm_method': 'browser'})
    assert len(jobs) == 1 and coverage['method'] == 'browser'
    assert calls == [ibm.SEARCH_API, ibm.SEARCH_API] and closed == [True]


def test_auto_uses_first_complete_success_without_mixing_partial_jobs(monkeypatch):
    def broken(company):
        raise BoardUnavailable('v2 unavailable during hybrid check')
    monkeypatch.setattr(ibm, '_read_hybrid', broken)
    replies(monkeypatch, [bulk([1], 1), bulk([1], 1)])
    jobs, coverage = ibm.read_board({**COMPANY, 'ibm_method': 'auto'})
    assert jobs[0]['scan_method'] == 'v1'
    assert coverage['requested_method'] == 'auto' and coverage['method'] == 'v1'
    assert coverage['fallback_errors'][0]['method'] == 'hybrid'


def test_auto_does_not_swallow_cancellation(monkeypatch):
    monkeypatch.setattr(ibm, '_read_hybrid', lambda c: (_ for _ in ()).throw(ScanCancelled('stop')))
    with pytest.raises(ScanCancelled):
        ibm.read_board({**COMPANY, 'ibm_method': 'auto'})


def test_unknown_method_is_not_a_silent_default():
    with pytest.raises(BoardUnavailable, match='Unknown IBM scan method'):
        ibm.read_board({**COMPANY, 'ibm_method': 'typo'})


def _fake_reader(*ids):
    def read(company):
        return [{'uid': f'ibm:ibm:{i}', 'title': str(i)} for i in ids], {'initial_total': len(ids)}
    return read


def _patch_all(monkeypatch, hybrid, v2, v1, countries, browser):
    monkeypatch.setattr(ibm, '_read_hybrid', hybrid)
    for name, reader in (('_read_v2', v2), ('_read_v1', v1),
                         ('_read_countries', countries), ('_read_browser', browser)):
        monkeypatch.setattr(methods, name, reader)


def test_combined_unions_every_method(monkeypatch):
    _patch_all(monkeypatch, _fake_reader(1, 2), _fake_reader(2, 3), _fake_reader(1, 4),
               _fake_reader(5), _fake_reader(5, 6))
    jobs, coverage = ibm.read_board({**COMPANY, 'ibm_method': 'combined'})
    assert sorted(j['uid'] for j in jobs) == [f'ibm:ibm:{i}' for i in range(1, 7)]
    assert all(j['scan_method'] == 'combined' for j in jobs)
    assert coverage['method'] == 'combined' and coverage['unique_jobs'] == 6
    assert {m: r['added'] for m, r in coverage['methods'].items()} == {
        'hybrid': 2, 'v2': 1, 'v1': 1, 'countries': 1, 'browser': 1}


def test_combined_keeps_verified_methods_when_one_fails(monkeypatch):
    def broken(company):
        raise BoardUnavailable('v1 down')
    _patch_all(monkeypatch, _fake_reader(1), _fake_reader(2), broken, _fake_reader(3), broken)
    jobs, coverage = ibm.read_board({**COMPANY, 'ibm_method': 'combined'})
    assert len(jobs) == 3
    assert [e['method'] for e in coverage['method_errors']] == ['v1', 'browser']


def test_combined_fails_when_no_method_verifies(monkeypatch):
    def broken(company):
        raise BoardUnavailable('down')
    _patch_all(monkeypatch, broken, broken, broken, broken, broken)
    with pytest.raises(BoardUnavailable, match='All combined IBM methods failed'):
        ibm.read_board({**COMPANY, 'ibm_method': 'combined'})


def test_combined_does_not_swallow_cancellation(monkeypatch):
    monkeypatch.setattr(ibm, '_read_hybrid', lambda c: (_ for _ in ()).throw(ScanCancelled('stop')))
    with pytest.raises(ScanCancelled):
        ibm.read_board({**COMPANY, 'ibm_method': 'combined'})
