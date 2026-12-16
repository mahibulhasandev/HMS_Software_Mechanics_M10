export function buildReportQueryParams({ period = 'monthly', date_from = '', date_to = '', account_id = '', category_id = '' }) {
  const dateParams = new URLSearchParams();
  if (date_from) dateParams.set('date_from', date_from);
  if (date_to) dateParams.set('date_to', date_to);

  const filterParams = new URLSearchParams(dateParams);
  if (account_id) filterParams.set('account_id', account_id);
  if (category_id) filterParams.set('category_id', category_id);

  const periodicParams = new URLSearchParams(dateParams);
  periodicParams.set('period', period);
  if (account_id) periodicParams.set('account_id', account_id);

  return {
    overviewQuery: dateParams.toString(),
    breakdownQuery: filterParams.toString(),
    periodicQuery: periodicParams.toString(),
  };
}

export function getDashboardPlaceholderState({ loading, error, overview }) {
  if (error) return 'error';
  if (loading && !overview) return 'loading';
  if (!overview) return 'empty';
  return 'ready';
}

export function isStaleHospitalResponse(currentHospitalId, requestHospitalId, currentSeq, requestSeq) {
  return currentHospitalId !== requestHospitalId || currentSeq !== requestSeq;
}
