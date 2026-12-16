import assert from 'node:assert/strict';
import test from 'node:test';

import {
  buildReportQueryParams,
  getDashboardPlaceholderState,
  isStaleHospitalResponse,
} from '../src/services/accountingReportsFlow.js';

test('buildReportQueryParams builds overview, breakdown, and periodic queries', () => {
  const res = buildReportQueryParams({
    period: 'daily',
    date_from: '2026-12-01',
    date_to: '2026-12-14',
    account_id: 'acct-1',
    category_id: 'cat-1',
  });
  assert.equal(res.overviewQuery, 'date_from=2026-12-01&date_to=2026-12-14');
  assert.equal(res.breakdownQuery, 'date_from=2026-12-01&date_to=2026-12-14&account_id=acct-1&category_id=cat-1');
  assert.equal(res.periodicQuery, 'date_from=2026-12-01&date_to=2026-12-14&period=daily&account_id=acct-1');
});

test('getDashboardPlaceholderState handles loading, error, empty, and ready states', () => {
  assert.equal(getDashboardPlaceholderState({ loading: true, error: null, overview: null }), 'loading');
  assert.equal(getDashboardPlaceholderState({ loading: false, error: 'Failed', overview: null }), 'error');
  assert.equal(getDashboardPlaceholderState({ loading: false, error: null, overview: null }), 'empty');
  assert.equal(getDashboardPlaceholderState({ loading: false, error: null, overview: { total_income: '100.00' } }), 'ready');
});

test('isStaleHospitalResponse rejects responses from previous hospital or superseded request', () => {
  assert.equal(isStaleHospitalResponse('hosp-b', 'hosp-a', 2, 2), true);
  assert.equal(isStaleHospitalResponse('hosp-a', 'hosp-a', 3, 2), true);
  assert.equal(isStaleHospitalResponse('hosp-a', 'hosp-a', 3, 3), false);
});
