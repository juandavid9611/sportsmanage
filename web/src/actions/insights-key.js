// SWR key (= request URL) of `GET /insights/{pillar}`. Pure (`node --test`): params sorted by name and
// empty ones dropped, so the same filters always share one cache entry (Panel deportivo and the
// Competencia hub read the same competitive key).

export function insightsKey(pillar, params = {}, base = '/insights') {
  const query = Object.keys(params)
    .filter((name) => params[name] !== undefined && params[name] !== null && params[name] !== '')
    .sort()
    .map((name) => `${name}=${encodeURIComponent(params[name])}`)
    .join('&');
  return `${base}/${pillar}${query ? `?${query}` : ''}`;
}
