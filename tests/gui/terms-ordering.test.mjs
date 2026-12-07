import assert from 'node:assert/strict'
import test from 'node:test'
import {termBuckets, termEntries, termsRequest} from '../../src/nomad_plugin_cawpile/gui/terms-ordering.mjs'

const schema = 'nomad_plugin_cawpile.schema_packages.schema_package.BookReading'
const month = `data.reading.reporting_month#${schema}`
const stars = `data.rating.whole_star_band#${schema}`
const genre = `data.book.main_genre#${schema}`

test('months request newest values before limiting the number of buckets', () => {
  assert.deepEqual(termsRequest(month, 5), {
    type: 'terms',
    size: 10000,
  })
  assert.equal(termsRequest(month, 10).size, 10000)
  const values = ['2025-12', '2026-03', '2026-12', '2027-01', '2026-01']
  assert.deepEqual(
    termEntries(month, Object.fromEntries(values.map(value => [value, {}]))).map(([value]) => value),
    ['2027-01', '2026-12', '2026-03', '2026-01', '2025-12'],
  )
  const buckets = values.map(value => ({value, count: value === '2027-01' ? 1 : 10}))
  const snapshot = structuredClone(buckets)
  assert.deepEqual(termBuckets(month, buckets).slice(0, 2).map(bucket => bucket.value), ['2027-01', '2026-12'])
  assert.deepEqual(buckets, snapshot)
})

test('whole stars render highest first despite JavaScript integer-key ordering', () => {
  const options = Object.fromEntries(['5', '4', '3', '2', '1', '0'].map(value => [value, {count: Number(value)}]))
  const snapshot = structuredClone(options)
  assert.deepEqual(termEntries(stars, options).map(([value]) => value), ['5', '4', '3', '2', '1', '0'])
  assert.deepEqual(termsRequest(stars, 5), {type: 'terms', size: 6})
  assert.deepEqual(termBuckets(stars, [{value: '1'}, {value: '0'}, {value: '5'}]).map(bucket => bucket.value), ['5', '1', '0'])
  assert.deepEqual(options, snapshot)
})

test('other Terms widgets keep their existing ordering and requests', () => {
  const options = {'Fiction': {count: 10}, 'Essays': {count: 2}}
  assert.deepEqual(termEntries(genre, options), Object.entries(options))
  assert.deepEqual(termsRequest(genre, 5), {type: 'terms', size: 5})
  const buckets = [{value: 'Fiction'}, {value: 'Essays'}]
  assert.equal(termBuckets(genre, buckets), buckets)
  assert.deepEqual(termsRequest('data.reading.reporting_month#another.Schema', 5), {type: 'terms', size: 5})
})
