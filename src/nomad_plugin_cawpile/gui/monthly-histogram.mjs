// Calendar-month histogram for the CAWPILE reporting-month index. Reuse NOMAD's
// search context so aggregates and bar filters follow the viewer's permissions.
export const reportingMonth = 'data.reading.reporting_month#nomad_plugin_cawpile.schema_packages.schema_package.BookReading'
export const monthlyAggregation = {type: 'terms', size: 10000, exclude_from_search: true}

export function monthNumber(value) {
  if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(value)) return undefined
  const [year, month] = value.split('-').map(Number)
  return year * 12 + month - 1
}

export function monthValue(number) {
  return `${Math.floor(number / 12)}`.padStart(4, '0') + `-${String(number % 12 + 1).padStart(2, '0')}`
}

export function monthBins(buckets, end, size = 12) {
  const counts = new Map(buckets.filter(bucket => monthNumber(bucket.value) !== undefined).map(bucket => [bucket.value, bucket.count]))
  const months = [...counts.keys()].map(monthNumber)
  const last = monthNumber(end) ?? (months.length ? Math.max(...months) : undefined)
  if (last === undefined) return []
  return Array.from({length: size}, (_, i) => {
    const value = monthValue(last - size + 1 + i)
    return {value, count: counts.get(value) || 0}
  })
}

export function toggleMonth(filter, month) {
  const next = new Set(filter || [])
  if (next.has(month)) next.delete(month)
  else next.add(month)
  return next
}

export function createMonthlyHistogram(React, useSearchContext, useTheme) {
  const h = React.createElement
  return function MonthlyHistogram({id}) {
    const theme = useTheme()
    const {useAgg, useFilterState, useSearchQuantityDefinition} = useSearchContext()
    const {searchQuantityDefinition, error} = useSearchQuantityDefinition(reportingMonth)
    const aggregate = useAgg(reportingMonth, true, `${id}_calendar_months`, monthlyAggregation, !!searchQuantityDefinition)
    const [filter, setFilter] = useFilterState(reportingMonth)
    const [end, setEnd] = React.useState(null)
    const bins = React.useMemo(() => monthBins(aggregate?.data || [], end), [aggregate, end])
    if (error) return h('div', {role: 'alert'}, error)
    if (!aggregate) return h('div', {role: 'status'}, 'Loading monthly reading counts…')
    if (!bins.length) return h('div', {role: 'status'}, 'No reading months match the current query.')
    const first = bins[0].value
    const last = bins.at(-1).value
    const total = bins.reduce((sum, bin) => sum + bin.count, 0)
    const maximum = Math.max(1, ...bins.map(bin => bin.count))
    const ticks = [...new Set([0, Math.ceil(maximum / 2), maximum])]
    const onMonth = month => setFilter(toggleMonth(filter, month), {queryMode: 'any'})
    const buttonStyle = {font: 'inherit', color: 'inherit', background: 'transparent', border: '1px solid', borderColor: theme.palette.divider, borderRadius: 4, padding: '2px 8px', cursor: 'pointer'}
    const button = (label, action) => h('button', {type: 'button', style: buttonStyle, onClick: action}, label)
    const plot = {left: 42, top: 20, bottom: 154, width: 900, step: 75}
    const barHeight = count => (plot.bottom - plot.top) * count / maximum
    return h('div', {style: {height: '100%', minHeight: 0, display: 'flex', flexDirection: 'column'}, 'data-testid': 'cawpile-monthly-histogram'},
      h('div', {style: {display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center', fontSize: '0.8rem'}},
        h('span', null, `${first} – ${last} · ${total} readings`),
        button('Earlier 12 months', () => setEnd(monthValue(monthNumber(last) - 12))),
        button('Latest 12 months', () => setEnd(null)),
        button('Later 12 months', () => setEnd(monthValue(monthNumber(last) + 12))),
        h('label', null, 'Ending month ', h('input', {type: 'month', 'aria-label': 'Histogram ending month', value: last, onChange: event => {if (monthNumber(event.target.value) !== undefined) setEnd(event.target.value)}, style: {...buttonStyle, colorScheme: theme.palette.mode}})),
      ),
      h('svg', {viewBox: '0 0 970 202', role: 'group', 'aria-label': `Reading records per month, ${first} to ${last}`, style: {width: '100%', flex: 1, minHeight: 100}},
        ...ticks.map(tick => h('g', {key: `tick-${tick}`},
          h('line', {x1: plot.left, x2: plot.left + plot.width, y1: plot.bottom - barHeight(tick), y2: plot.bottom - barHeight(tick), stroke: 'currentColor', opacity: .15}),
          h('text', {x: plot.left - 10, y: plot.bottom - barHeight(tick) + 4, fill: 'currentColor', textAnchor: 'end', fontSize: 12}, tick),
        )),
        ...bins.map((bin, i) => {
          const x = plot.left + i * plot.step
          const selected = filter?.has(bin.value)
          const label = `${bin.value}: ${bin.count} reading${bin.count === 1 ? '' : 's'}`
          return h('g', {key: bin.value, role: 'button', tabIndex: 0, 'aria-label': label, 'aria-pressed': !!selected, onClick: () => onMonth(bin.value), onKeyDown: event => {if (event.key === 'Enter' || event.key === ' ') {event.preventDefault(); onMonth(bin.value)}}, style: {cursor: 'pointer'}},
            h('title', null, label),
            h('rect', {x: x + 5, y: plot.top, width: plot.step - 10, height: plot.bottom - plot.top, fill: 'transparent'}),
            h('rect', {x: x + 5, y: plot.bottom - barHeight(bin.count), width: plot.step - 10, height: Math.max(1, barHeight(bin.count)), fill: selected ? theme.palette.secondary.main : theme.palette.primary.main, opacity: filter?.size && !selected ? .45 : 1}),
            h('text', {x: x + plot.step / 2, y: plot.bottom - barHeight(bin.count) - 5, fill: 'currentColor', textAnchor: 'middle', fontSize: 12}, bin.count),
            h('text', {x: x + plot.step / 2, y: plot.bottom + 18, fill: 'currentColor', textAnchor: 'middle', fontSize: 12}, bin.value),
          )
        }),
        h('text', {x: plot.left + plot.width / 2, y: 198, fill: 'currentColor', textAnchor: 'middle', fontSize: 12}, 'Reporting month'),
      ),
    )
  }
}
