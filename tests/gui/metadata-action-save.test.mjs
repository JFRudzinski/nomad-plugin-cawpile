import assert from 'node:assert/strict'
import test from 'node:test'
import {saveMetadataAction, searchTitleDefault} from '../../src/nomad_plugin_cawpile/gui/metadata-action-save.mjs'

const schema = 'nomad_plugin_cawpile.schema_packages.schema_package.BookReading'

test('the visible search title follows an unsaved book title while keeping explicit overrides', () => {
  const archive = {getValue: path => {
    assert.equal(path, 'data/book/title')
    return 'Human Acts'
  }}
  assert.equal(searchTitleDefault(undefined, archive, 'data/metadata_lookup/query_title'), 'Human Acts')
  assert.equal(searchTitleDefault('Override', archive, 'data/metadata_lookup/query_title'), 'Override')
  assert.equal(searchTitleDefault(undefined, archive, 'data/metadata_lookup/query_author'), undefined)
})

function fixture() {
  const raw = {data: {m_def: schema, book: {title: 'Existing', authors: [{name: 'Preserved author'}]}, reading: {hours_listened: 3}, metadata_lookup: {}}}
  // Deliberately omit the author's unopened subsection from the GUI snapshot.
  const data = {m_def: schema, book: {title: 'Existing'}, metadata_lookup: {find_candidates: true}}
  const calls = []
  const archive = {entry: {entry_id: 'entry'}, getValue: path => {
    assert.equal(path, 'data')
    return data
  }, changeStack: [{path: 'data/metadata_lookup/query_title', action: 'upsert', new_value: 'Title alone', oldValue: undefined}]}
  archive.clearChangeStack = () => { archive.changeStack = [] }
  archive.submitElementChange = (path, action, value, index, skipChangeStack) => {
    assert.equal(skipChangeStack, true)
    const keys = path.split('/').slice(1)
    let target = data
    for (const key of keys.slice(0, -1)) target = target[key]
    target[keys.at(-1)] = value
  }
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
  assert.equal(archive.changeStack.length, 0, 'Submitted edits are cleared only after success.')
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

test('using a Book suggestion submits its identity and leaves unrelated drafts unsaved', async () => {
  const {data, calls, archive, api} = fixture()
  data.metadata_lookup.find_candidates = false
  data.book.series_suggestions = [{suggestion_id: 'a-current-suggestion', use_suggestion: true}]
  archive.changeStack = [{path: 'data/reading/hours_listened', action: 'upsert', new_value: 7}]
  await saveMetadataAction(api, archive, structuredClone)
  assert.deepEqual(calls[0].payload.changes.map(({path, new_value}) => [path, new_value]), [
    ['data/metadata_lookup/classification_choice', 'a-current-suggestion'],
    ['data/metadata_lookup/apply_classification', true],
  ])
  assert.equal(archive.changeStack[0].new_value, 7)
  assert.equal(data.book.series_suggestions[0].use_suggestion, false)
})

test('ambiguous commands and failed saves do not report success', async () => {
  const {data, calls, archive, api} = fixture()
  data.metadata_lookup.apply_changes = true
  await assert.rejects(saveMetadataAction(api, archive, structuredClone), /one metadata action/)
  assert.deepEqual(calls, [])
  delete data.metadata_lookup.apply_changes
  data.metadata_lookup.find_candidates = true
  api.post = async () => { throw new Error('Save failed') }
  await assert.rejects(saveMetadataAction(api, archive, structuredClone), /Save failed/)
  assert.equal(archive.changeStack.length, 1)
})

test('edits typed during automatic loading remain available for Save', async () => {
  const {archive, api} = fixture()
  const original = api.post
  api.post = async (...args) => {
    await original(...args)
    archive.changeStack.push({path: 'data/book/title', action: 'upsert', new_value: 'Concurrent correction'})
  }
  await saveMetadataAction(api, archive, structuredClone)
  assert.equal(archive.changeStack.at(-1).new_value, 'Concurrent correction')
})

test('a second click cannot dispatch another action while the first is waiting', async () => {
  const {data, archive, api} = fixture()
  let release
  api.post = () => new Promise(resolve => { release = resolve })
  const first = saveMetadataAction(api, archive, structuredClone)
  data.metadata_lookup.find_candidates = true
  await assert.rejects(saveMetadataAction(api, archive, structuredClone), /Wait for the current/)
  release()
  assert.equal(await first, true)
})

test('finding editions saves the book identity and requests navigation to its first loaded edition', async () => {
  const {data, raw, calls, archive, api} = fixture()
  archive.changeStack = []
  data.metadata_lookup = {book_candidates: [{record_id: '/works/OL1W', kind: 'work', result_fingerprint: 'search-results', choose_book: true}]}
  const edit = api.post
  api.post = async (url, body) => {
    if (url.endsWith('/edit')) return edit(url, body)
    calls.push({url, payload: body})
    return {data: {archive: {data: {metadata_lookup: {
      workflow_status: 'COMPLETED', request: {operation: 'editions', record_id: '/works/OL1W'},
      edition_candidates: [{record_id: '/books/OL1M'}],
    }}}}}
  }
  assert.deepEqual(await saveMetadataAction(api, archive, structuredClone), {navigation: 'data/metadata_lookup/edition_candidates/0'})
  assert.equal(data.metadata_lookup.book_candidates[0].choose_book, false)
  assert.deepEqual(raw.data.metadata_lookup.selection, {record_id: '/works/OL1W', scope: 'work', result_fingerprint: 'search-results', operation: 'editions'})
  assert.equal(raw.data.metadata_lookup.choose_candidate, true)
  assert.equal(calls[1].url, 'entries/entry/archive/query')
  assert(!calls[0].payload.changes.some(change => /choose_book/.test(change.path)))
  assert.deepEqual(raw.data.book.authors, [{name: 'Preserved author'}])
})

test('choosing an edition opens Book and retains newly typed edits while waiting', async () => {
  const {data, archive, api} = fixture()
  archive.changeStack = []
  data.metadata_lookup = {candidates: [{record_id: '/books/OL2M', kind: 'edition', result_fingerprint: 'editions', choose_edition: true}]}
  const edit = api.post
  api.post = async (url, body) => {
    if (url.endsWith('/edit')) return edit(url, body)
    return {data: {archive: {data: {metadata_lookup: {workflow_status: 'COMPLETED', request: {operation: 'resolve', record_id: '/books/OL2M'}, workflow_id: 'workflow', filled_workflow_id: 'workflow'}}}}}
  }
  assert.deepEqual(await saveMetadataAction(api, archive, structuredClone), {navigation: 'data/book'})
  const original = api.post
  api.post = async (...args) => {
    const response = await original(...args)
    if (args[0].endsWith('/archive/query')) archive.changeStack.push({path: 'data/book/title', new_value: 'New edit'})
    return response
  }
  data.metadata_lookup.candidates[0].choose_edition = true
  assert.equal(await saveMetadataAction(api, archive, structuredClone), true)
  assert.equal(archive.changeStack[0].new_value, 'New edit')
})

test('a reused candidate section does not retain the previous book button when selecting an edition', async () => {
  const {data, archive, api, calls} = fixture()
  archive.changeStack = []
  const candidate = {record_id: '/works/OL1W', kind: 'work', result_fingerprint: 'works', choose_book: true}
  data.metadata_lookup = {candidates: [candidate]}
  const edit = api.post
  api.post = async (url, body) => {
    if (url.endsWith('/edit')) return edit(url, body)
    return {data: {archive: {data: {metadata_lookup: {workflow_status: 'COMPLETED', request: {operation: 'resolve'}}}}}}
  }
  await saveMetadataAction(api, archive, structuredClone)
  Object.assign(candidate, {record_id: '/books/OL1M', kind: 'edition', result_fingerprint: 'editions', choose_edition: true})
  await saveMetadataAction(api, archive, structuredClone)
  assert.equal(calls.filter(call => call.url.endsWith('/edit')).length, 2)
  assert.equal(candidate.choose_book, false)
  assert.equal(candidate.choose_edition, false)
})

test('advanced controls dispatch the parent command without replacing unread options', async () => {
  const {data, raw, archive, api} = fixture()
  archive.changeStack = []
  raw.data.metadata_lookup.more_options = {query_isbn: '9780140328721', query_publisher: 'Keep me'}
  data.metadata_lookup = {more_options: {load_results: true}}
  const edit = api.post
  api.post = async (url, body) => {
    if (url.endsWith('/edit')) return edit(url, body)
    return {data: {archive: {data: {metadata_lookup: {workflow_status: 'RUNNING'}}}}}
  }
  assert.deepEqual(await saveMetadataAction(api, archive, structuredClone), {navigation: 'data/metadata_lookup'})
  assert.equal(raw.data.metadata_lookup.load_results, true)
  assert.equal(raw.data.metadata_lookup.more_options.query_publisher, 'Keep me')
})

test('missing candidate identity and ambiguous nested actions cannot dispatch', async () => {
  const {data, calls, archive, api} = fixture()
  data.metadata_lookup = {candidates: [{choose_book: true}]}
  await assert.rejects(saveMetadataAction(api, archive, structuredClone), /Reopen a current candidate/)
  assert.equal(calls.length, 0)
  data.metadata_lookup = {candidates: [{choose_book: true, review_work: true, kind: 'work', record_id: '/works/OL1W', result_fingerprint: 'results'}]}
  await assert.rejects(saveMetadataAction(api, archive, structuredClone), /one metadata action/)
  assert.equal(calls.length, 0)
})

test('broader search saves the visible title and preserves unread book results', async () => {
  const {data, raw, api, archive} = fixture()
  archive.changeStack = []
  raw.data.metadata_lookup.book_candidates = [{record_id: '/works/OL1W'}]
  data.metadata_lookup = {find_broad_candidates: true}
  await saveMetadataAction(api, archive, structuredClone)
  assert.equal(raw.data.metadata_lookup.find_broad_candidates, true)
  assert.equal(raw.data.metadata_lookup.query_title, data.book.title)
  assert.equal(raw.data.metadata_lookup.book_candidates[0].record_id, '/works/OL1W')
})

test('editing the same field in place while waiting keeps the newer value unsaved', async () => {
  const {data, api, archive} = fixture()
  const change = {path: 'data/metadata_lookup/query_title', action: 'upsert', new_value: 'Old title'}
  archive.changeStack = [change]
  data.metadata_lookup = {find_broad_candidates: true, query_title: 'Old title'}
  const post = api.post
  api.post = async (...args) => {
    const response = await post(...args)
    change.new_value = 'Newer title typed during lookup'
    return response
  }
  await saveMetadataAction(api, archive, structuredClone)
  assert.equal(archive.changeStack.length, 1)
  assert.equal(archive.changeStack[0].new_value, 'Newer title typed during lookup')
})

test('continuing without an edition fills Book and navigates there', async () => {
  const {data, raw, api, archive} = fixture()
  archive.changeStack = []
  data.metadata_lookup = {book_candidates: [{record_id: '/works/OL1W', kind: 'work', result_fingerprint: 'books', review_work: true}]}
  const edit = api.post
  api.post = async (url, body) => {
    if (url.endsWith('/edit')) return edit(url, body)
    return {data: {archive: {data: {metadata_lookup: {
      workflow_status: 'COMPLETED', workflow_id: 'work-fill', filled_workflow_id: 'work-fill',
      request: {operation: 'resolve', record_id: '/works/OL1W'},
    }}}}}
  }
  assert.deepEqual(await saveMetadataAction(api, archive, structuredClone), {navigation: 'data/book'})
  assert.equal(raw.data.metadata_lookup.selection.operation, 'resolve')
})

test('a pending or failed resolution stays on lookup until Book is filled', async () => {
  for (const filled of [undefined, 'older-workflow']) {
    const {data, api, archive} = fixture()
    archive.changeStack = []
    data.metadata_lookup = {load_results: true}
    const edit = api.post
    api.post = async (url, body) => {
      if (url.endsWith('/edit')) return edit(url, body)
      return {data: {archive: {data: {metadata_lookup: {
        workflow_status: 'COMPLETED', workflow_id: 'current', filled_workflow_id: filled,
        request: {operation: 'resolve'},
      }}}}}
    }
    assert.deepEqual(await saveMetadataAction(api, archive, structuredClone), {navigation: 'data/metadata_lookup'})
  }
})

test('catalogue replacement asks once and sends a second write only for confirmation or cancellation', async () => {
  for (const accept of [true, false]) {
    const {api, archive, calls, data} = fixture()
    archive.changeStack = [{path: 'data/reading/hours_listened', action: 'upsert', new_value: 6}]
    data.metadata_lookup = {edition_candidates: [{record_id: '/books/OL1M', kind: 'edition', result_fingerprint: 'edition-list', choose_edition: true}]}
    let completed = false
    const staged = {token: 'replacement-1', title: 'Book', scope: 'edition', clears: ['ISBN'], replaces: [], retained: []}
    api.post = async (url, body) => {
      calls.push({url, body})
      if (url.endsWith('/edit')) {
        completed = body.changes.some(change => change.path.endsWith('/confirm_replacement'))
        return {}
      }
      return {data: {archive: {data: {metadata_lookup: {
        request: {operation: 'resolve', record_id: '/books/OL1M'},
        workflow_status: 'COMPLETED', workflow_id: 'workflow',
        ...(completed ? {filled_workflow_id: 'workflow'} : {replacement: staged}),
      }}}}}
    }
    let prompts = 0
    await saveMetadataAction(api, archive, structuredClone, async replacement => {
      prompts++
      assert.deepEqual(replacement.clears, ['ISBN'])
      assert.equal(calls.filter(call => call.url.endsWith('/edit')).length, 1)
      return accept
    })
    const writes = calls.filter(call => call.url.endsWith('/edit'))
    assert.equal(prompts, 1)
    assert.equal(writes.length, 2)
    assert.equal(writes[1].body.changes[0].new_value, 'replacement-1')
    assert.equal(writes[1].body.changes[1].path, `data/metadata_lookup/${accept ? 'confirm' : 'cancel'}_replacement`)
    assert.equal(archive.changeStack[0].new_value, 6)
    assert(!writes.flatMap(write => write.body.changes).some(change => change.path.startsWith('data/reading/')))
  }
})
