// Applied by the CAWPILE distro to NOMAD GUI 2.0.1's Terms component.
const schema = 'nomad_plugin_cawpile.schema_packages.schema_package.BookReading'
const descending = new Set([
  `data.reading.reporting_month#${schema}`,
  `data.rating.whole_star_band#${schema}`,
])

export function termsRequest(quantity, size) {
  if (!descending.has(quantity)) return {type: 'terms', size}
  // NOMAD 2.0.1 cannot mix paginated aggregations with the dashboard's
  // exclude_from_search aggregations. Fetch these small category sets before
  // sorting instead. 10,000 months covers over eight centuries of readings.
  const limit = quantity.startsWith('data.rating.') ? 6 : 10000
  return {type: 'terms', size: Math.max(size, limit)}
}

export function termBuckets(quantity, buckets) {
  if (!descending.has(quantity)) return buckets
  return [...buckets].sort((a, b) => String(b.value).localeCompare(String(a.value), 'en', {numeric: true}))
}

export function termEntries(quantity, options) {
  const entries = Object.entries(options)
  if (descending.has(quantity)) {
    // Sort after Object.entries because JavaScript enumerates integer keys
    // (whole stars) in ascending order regardless of API response order.
    entries.sort(([a], [b]) => b.localeCompare(a, 'en', {numeric: true}))
  }
  return entries
}
