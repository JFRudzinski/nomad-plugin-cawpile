import assert from 'node:assert/strict'
import test from 'node:test'
import {
  initializeReadingMonth, localReadingMonth, readingCalendarError, readingCalendarValue, readingSchema,
} from '../../src/nomad_plugin_cawpile/gui/reading-controls.mjs'

const monthField = 'data/reading/reported_month'

test('create from schema stores the local month and preserves existing months', () => {
  const localBoundary = {getFullYear: () => 2026, getMonth: () => 11}
  assert.equal(localReadingMonth(localBoundary), '2026-12')
  const template = {m_def: readingSchema, reading: {status: 'Planned'}}
  const created = initializeReadingMonth(template, localBoundary)
  assert.deepEqual(created.reading, {status: 'Planned', reported_month: '2026-12'})
  assert.equal(template.reading.reported_month, undefined)
  assert.equal(initializeReadingMonth(created, new Date(2027, 0, 1)), created)
  const other = {m_def: 'other.Schema'}
  assert.equal(initializeReadingMonth(other, localBoundary), other)
})

test('an older reading shows its effective month and keeps a keyboard draft', () => {
  const now = new Date(2026, 11, 23)
  assert.equal(readingCalendarValue(monthField, undefined, {reporting_month: '2024-02'}, now), '2024-02')
  assert.equal(readingCalendarValue(monthField, undefined, {}, now), '2026-12')
  assert.equal(readingCalendarValue(monthField, '', {}, now), '')
  assert.match(readingCalendarError(monthField, '2024-00'), /valid reading month/)
})

test('calendar errors cover leap days, ordering, and independent reading months', () => {
  assert.equal(readingCalendarError('data/reading/ended_on', '2024-02-29', {started_on: '2024-02-28'}), '')
  assert.match(readingCalendarError('data/reading/ended_on', '2025-02-29'), /valid date/)
  assert.match(readingCalendarError('data/reading/started_on', '2024-03-01', {ended_on: '2024-02-29'}), /on or after/)
  assert.equal(readingCalendarError(monthField, '2024-01', {ended_on: '2024-03-01'}), '')
})
