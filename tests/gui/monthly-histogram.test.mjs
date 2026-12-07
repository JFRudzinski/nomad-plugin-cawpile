import assert from 'node:assert/strict'
import test from 'node:test'
import {monthBins, monthNumber, monthValue, toggleMonth} from '../../src/nomad_plugin_cawpile/gui/monthly-histogram.mjs'

test('default histogram uses exactly 12 calendar months ending at the latest record', () => {
  const buckets = [{value: '2025-12', count: 99}, {value: '2026-01', count: 8}, {value: '2026-12', count: 2}]
  const bins = monthBins(buckets)
  assert.equal(bins.length, 12)
  assert.deepEqual(bins[0], {value: '2026-01', count: 8})
  assert.deepEqual(bins[11], {value: '2026-12', count: 2})
  assert.deepEqual(bins[1], {value: '2026-02', count: 0})
  assert.equal(bins.reduce((sum, bin) => sum + bin.count, 0), 10)
  assert.deepEqual(buckets[0], {value: '2025-12', count: 99})
})

test('calendar windows cross years and retain empty months without day or timezone arithmetic', () => {
  const bins = monthBins([{value: '2026-02', count: 1}], '2026-03')
  assert.equal(bins[0].value, '2025-04')
  assert.equal(bins.at(-1).value, '2026-03')
  assert.deepEqual(bins.at(-2), {value: '2026-02', count: 1})
  assert.equal(monthValue(monthNumber('2026-01') - 1), '2025-12')
  assert.equal(monthValue(monthNumber('2026-12') + 1), '2027-01')
  assert.equal(monthBins([], '2026-12').length, 12)
  assert.deepEqual(monthBins([]), [])
  assert.deepEqual(monthBins([{value: 'invalid', count: 1}]), [])
  assert.equal(monthNumber('2026-13'), undefined)
})

test('bar selection toggles NOMAD month terms without mutating existing filters', () => {
  const filter = new Set(['2026-01'])
  assert.deepEqual([...toggleMonth(filter, '2026-12')], ['2026-01', '2026-12'])
  assert.deepEqual([...toggleMonth(filter, '2026-01')], [])
  assert.deepEqual([...filter], ['2026-01'])
  assert.deepEqual([...toggleMonth(undefined, '2026-12')], ['2026-12'])
})
