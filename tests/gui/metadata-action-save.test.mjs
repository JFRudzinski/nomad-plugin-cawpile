import assert from 'node:assert/strict'
import test from 'node:test'
import {saveMetadataAction} from '../../src/nomad_plugin_cawpile/gui/metadata-action-save.mjs'

const schema = 'nomad_plugin_cawpile.schema_packages.schema_package.BookReading'

function fixture() {
  const raw = {data: {m_def: schema, book: {title: 'Existing', authors: [{name: 'Preserved author'}]}, reading: {hours_listened: 3}, metadata_lookup: {}}}
  // Deliberately omit the author's unopened subsection from the GUI snapshot.
  const data = {m_def: schema, book: {title: 'Existing'}, metadata_lookup: {find_candidates: true}}
  const calls = []
  const archive = {entry: {entry_id: 'entry'}, getValue: path => {
    assert.equal(path, 'data')
    return data
  }, changeStack: [{path: 'data/metadata_lookup/query_title', action: 'upsert', new_value: 'Title alone', oldValue: undefined}]}
  const api = {post: async (url, payload) => {
    calls.push({url, payload})
    for (const {path, new_value} of payload.changes) {
      const keys = path.split('/')
      let target = raw
      for (const key of keys.slice(0, -1)) target = target[key]
      target[keys.at(-1)] = new_value
    }
  }}
  return {raw, data, calls, archive, api}
}

test('action saves pending inputs and its command without replacing untouched raw sections', async () => {
  const {raw, calls, archive, api} = fixture()
  assert.equal(await saveMetadataAction(api, archive, structuredClone), true)
  assert.equal(calls[0].url, 'entries/entry/edit')
  assert.equal(calls[0].payload.changes.length, 2)
  assert.equal(raw.data.metadata_lookup.query_title, 'Title alone')
  assert.equal(raw.data.metadata_lookup.find_candidates, true)
  assert.deepEqual(raw.data.book.authors, [{name: 'Preserved author'}])
  assert.equal(raw.data.reading.hours_listened, 3)
  assert.equal(archive.changeStack.length, 1, 'The caller clears edits only after success.')
})

test('checked and unchecked field selections use the same edit request as Apply', async () => {
  const {raw, data, calls, archive, api} = fixture()
  data.metadata_lookup = {apply_changes: true}
  raw.data.metadata_lookup.changes = [{accept: false}, {accept: true}]
  archive.changeStack = [{path: 'data/metadata_lookup/changes/0/accept', new_value: true}, {path: 'data/metadata_lookup/changes/1/accept', new_value: false}]
  await saveMetadataAction(api, archive, structuredClone)
  assert.deepEqual(calls[0].payload.changes.map(change => change.new_value), [true, false, true])
})

test('other schemas and entries without a metadata command keep native behavior', async () => {
  const {data, calls, archive, api} = fixture()
  data.m_def = 'another.Schema'
  assert.equal(await saveMetadataAction(api, archive, structuredClone), false)
  data.m_def = schema
  data.metadata_lookup.find_candidates = false
  assert.equal(await saveMetadataAction(api, archive, structuredClone), false)
  assert.deepEqual(calls, [])
})

test('ambiguous commands and failed saves do not report success', async () => {
  const {data, calls, archive, api} = fixture()
  data.metadata_lookup.apply_changes = true
  await assert.rejects(saveMetadataAction(api, archive, structuredClone), /one metadata action/)
  assert.deepEqual(calls, [])
  delete data.metadata_lookup.apply_changes
  api.post = async () => { throw new Error('Save failed') }
  await assert.rejects(saveMetadataAction(api, archive, structuredClone), /Save failed/)
  assert.equal(archive.changeStack.length, 1)
})
