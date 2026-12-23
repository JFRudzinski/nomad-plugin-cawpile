export const readingSchema = 'nomad_plugin_cawpile.schema_packages.schema_package.BookReading'

const calendarFields = {
  'data/reading/started_on': ['Date started', 'date', 'YYYY-MM-DD'],
  'data/reading/ended_on': ['Date finished or stopped', 'date', 'YYYY-MM-DD'],
  'data/reading/reported_month': ['Reading month', 'month', 'YYYY-MM'],
}

export function localReadingMonth(now = new Date()) {
  return `${String(now.getFullYear()).padStart(4, '0')}-${String(now.getMonth() + 1).padStart(2, '0')}`
}

export function initializeReadingMonth(data, now = new Date()) {
  if (data.m_def !== readingSchema || data.reading?.reported_month) return data
  const end = data.reading?.ended_on
  const month = validDate(end) ? end.slice(0, 7) : localReadingMonth(now)
  return {...data, reading: {...data.reading, reported_month: month}}
}

function validDate(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value) || value.startsWith('0000')) return false
  const date = new Date(`${value}T00:00:00Z`)
  return !Number.isNaN(date.valueOf()) && date.toISOString().slice(0, 10) === value
}

export function readingCalendarField(path) {
  return Object.hasOwn(calendarFields, path)
}

export function readingCalendarValue(path, value, reading, now = new Date()) {
  if (path !== 'data/reading/reported_month') return value ?? ''
  return value ?? reading?.reporting_month ?? localReadingMonth(now)
}

export function readingCalendarError(path, value, reading) {
  if (path === 'data/reading/reported_month') {
    if (!value) return 'Choose a reading month.'
    return validDate(`${value}-01`) ? '' : 'Enter a valid reading month in YYYY-MM format.'
  }
  if (!value) return ''
  if (!validDate(value)) return 'Enter a valid date in YYYY-MM-DD format.'
  const start = path === 'data/reading/started_on' ? value : reading?.started_on
  const end = path === 'data/reading/ended_on' ? value : reading?.ended_on
  return validDate(start) && validDate(end) && end < start
    ? 'The finish or stop date must be on or after the start date.' : ''
}

export function createReadingCalendar(React) {
  const {createElement: h, useId, useRef, useState} = React
  return function ReadingCalendar({path, value, archive, onChange}) {
    const id = useId()
    const picker = useRef(null)
    const [separatePicker, showSeparatePicker] = useState(
      () => typeof HTMLInputElement.prototype.showPicker !== 'function',
    )
    const reading = archive.getValue('data/reading')
    const [label, type, placeholder] = calendarFields[path]
    const displayValue = readingCalendarValue(path, value, reading)
    const error = readingCalendarError(path, displayValue, reading)
    const hint = type === 'month' ? 'This month groups the entry in your reading charts.' : ''
    const pickerFormat = type === 'month' ? /^\d{4}-\d{2}$/ : /^\d{4}-\d{2}-\d{2}$/
    return h('div', {style: {width: '100%', display: 'grid', gap: '0.25rem', padding: '0.35rem 0'}},
      h('label', {htmlFor: id}, label),
      h('div', {style: {display: 'flex', alignItems: 'center', gap: '0.4rem', position: 'relative'}},
        h('input', {
          id, value: displayValue, placeholder, onChange: event => onChange(event.target.value),
          'aria-invalid': Boolean(error), 'aria-describedby': error || hint ? `${id}-help` : undefined,
          style: {font: 'inherit', color: 'inherit', background: 'transparent', border: '1px solid GrayText',
            borderRadius: '4px', padding: '0.55rem 0.7rem', width: 'min(16rem, 80%)'},
        }),
        !separatePicker && h('button', {
          type: 'button',
          'aria-label': `Choose ${label.toLowerCase()}`,
          onClick: () => {
            try { picker.current.showPicker() } catch { showSeparatePicker(true) }
          },
          style: {font: 'inherit', padding: '0.45rem 0.6rem'},
        }, type === 'month' ? 'Choose month' : 'Choose date'),
        h('input', {
          ref: picker, type, value: pickerFormat.test(displayValue) && !error ? displayValue : '',
          'aria-label': `Choose ${label.toLowerCase()}`, title: `Choose ${label.toLowerCase()}`,
          'aria-hidden': separatePicker ? undefined : true, tabIndex: separatePicker ? undefined : -1,
          onChange: event => { if (event.target.value) onChange(event.target.value) },
          style: separatePicker
            ? {font: 'inherit', color: 'inherit', colorScheme: 'light dark', maxWidth: '10rem'}
            : {position: 'absolute', width: '1px', opacity: 0, pointerEvents: 'none'},
        }),
      ),
      error || hint ? h('small', {id: `${id}-help`, role: error ? 'alert' : undefined}, error || hint) : null,
    )
  }
}
