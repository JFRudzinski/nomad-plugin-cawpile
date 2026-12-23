import {localReadingMonth, readingSchema} from './reading-controls.mjs'
const commands = ['open_options', 'find_candidates', 'find_broad_candidates', 'show_editions', 'next_editions', 'previous_editions', 'review_candidate', 'load_results', 'refresh_preview', 'apply_changes']
const pending = new WeakSet()

const lookupPath = 'data/metadata_lookup'
const optionCommands = ['find_candidates', 'show_editions', 'load_results', 'refresh_preview']
const candidateCommands = ['choose_book', 'choose_edition', 'review_work']
const candidateCollections = ['book_candidates', 'edition_candidates', 'candidates']
const suggestionCollections = ['genre_suggestions', 'subgenre_suggestions', 'series_suggestions']

function resetButtonFlags(archive, state, book) {
  const reset = (section, path, buttons) => {
    for (const button of buttons) {
      if (section?.[button] === true) {
        archive.submitElementChange(`${path}/${button}`, 'upsert', false, undefined, true)
      }
    }
  }
  reset(state, lookupPath, commands)
  reset(state?.more_options, `${lookupPath}/more_options`, optionCommands)
  for (const collection of candidateCollections) {
    state?.[collection]?.forEach((candidate, index) => reset(candidate, `${lookupPath}/${collection}/${index}`, candidateCommands))
  }
  for (const collection of suggestionCollections) {
    book?.[collection]?.forEach((candidate, index) => reset(candidate, `data/book/${collection}/${index}`, ['use_suggestion']))
  }
}

export function searchTitleDefault(value, archive, path) {
  if (path === `${lookupPath}/query_title` && (value === undefined || value === null || value === '')) {
    return archive.getValue('data/book/title') || ''
  }
  return value
}

function requestedCommands(state, book) {
  const requests = commands.filter(command => state?.[command] === true).map(command => ({command, navigate: ['open_options', 'next_editions', 'previous_editions', 'load_results', 'review_candidate'].includes(command)}))
  for (const command of optionCommands) {
    if (state?.more_options?.[command] === true) requests.push({command: command === 'show_editions' ? 'load_edition_page' : command, navigate: true})
  }
  for (const candidate of candidateCollections.flatMap(collection => state?.[collection] || [])) {
    for (const [button, operation] of [['choose_book', 'editions'], ['choose_edition', 'resolve'], ['review_work', 'resolve']]) {
      if (candidate?.[button] !== true) continue
      if (!candidate.record_id || !candidate.result_fingerprint ||
          (button === 'choose_edition' ? candidate.kind !== 'edition' : candidate.kind !== 'work')) {
        throw new Error('Reopen a current candidate before choosing it.')
      }
      requests.push({command: 'choose_candidate', selection: {
        record_id: candidate.record_id, scope: candidate.kind,
        result_fingerprint: candidate.result_fingerprint, operation,
      }, navigate: true})
    }
  }
  for (const suggestion of suggestionCollections.flatMap(collection => book?.[collection] || [])) {
    if (suggestion?.use_suggestion !== true) continue
    if (!suggestion.suggestion_id) throw new Error('Reopen a current catalogue suggestion.')
    requests.push({command: 'apply_classification', suggestionId: suggestion.suggestion_id, navigate: true})
  }
  return requests
}

async function readActionState(api, entryId) {
  const response = await api.post(`entries/${entryId}/archive/query`, {required: {data: {metadata_lookup: {
    workflow_status: '*', workflow_id: '*', filled_workflow_id: '*', request: '*',
    edition_candidates: '*', replacement: '*',
  }}}})
  return response?.data?.archive?.data?.metadata_lookup
}

function destination(state, request) {
  if (state?.workflow_status !== 'COMPLETED') return lookupPath
  if (request.selection && state.request?.record_id !== request.selection.record_id) return lookupPath
  if (state.request?.operation === 'resolve' && state.workflow_id && state.filled_workflow_id === state.workflow_id) {
    return 'data/book'
  }
  if (state.request?.operation === 'editions' && state.edition_candidates?.length) {
    return `${lookupPath}/edition_candidates/0`
  }
  return lookupPath
}

function askToReplace(replacement) {
  return new Promise(resolve => {
    const dialog = document.createElement('dialog')
    const form = document.createElement('form')
    form.method = 'dialog'
    dialog.setAttribute('aria-label', 'Replace book metadata?')
    Object.assign(dialog.style, {
      colorScheme: 'light dark', border: '1px solid GrayText', borderRadius: '8px',
      padding: '1.5rem', width: 'min(28rem, calc(100vw - 3rem))', font: 'inherit',
    })
    const paragraph = (tag, content) => {
      const element = document.createElement(tag)
      element.textContent = content
      form.append(element)
    }
    paragraph('h2', 'Replace book metadata?')
    paragraph('p', [replacement.title, replacement.edition || 'Edition not selected'].join(' · '))
    if (replacement.replaces.length) paragraph('p', `Replace ${replacement.replaces.join(', ')}.`)
    if (replacement.clears.length) paragraph('p', `Clear ${replacement.clears.join(', ')}.`)
    if (replacement.retained.length) {
      paragraph('p', `Check your saved ${replacement.retained.map(field => field.label).join(', ')} for this selection.`)
    }
    const buttons = document.createElement('div')
    Object.assign(buttons.style, {display: 'flex', justifyContent: 'flex-end', gap: '0.75rem'})
    for (const [label, value] of [['Cancel', 'cancel'], ['Replace metadata', 'replace']]) {
      const button = document.createElement('button')
      button.type = 'submit'
      button.value = value
      button.autofocus = value === 'cancel'
      button.textContent = label
      Object.assign(button.style, {font: 'inherit', padding: '0.45rem 0.75rem'})
      buttons.append(button)
    }
    form.append(buttons)
    dialog.append(form)
    dialog.addEventListener('close', () => {
      const confirmed = dialog.returnValue === 'replace'
      dialog.remove()
      resolve(confirmed)
    }, {once: true})
    document.body.append(dialog)
    try {
      dialog.showModal()
    } catch (error) {
      dialog.remove()
      throw error
    }
  })
}

function affectsSelection({path}) {
  return path === 'data' || path === 'data/book' || path.startsWith('data/book/') ||
    ['data/reading', 'data/reading/status', 'data/reading/pages_read', 'data/reading/series_or_standalone'].includes(path)
}

async function finishAction(api, entryId, request, confirm, archive) {
  if (!request.navigate) return undefined
  if (request.command === 'open_options') return `${lookupPath}/more_options`
  if (request.command === 'apply_classification') return 'data/book'
  let state
  try {
    state = await readActionState(api, entryId)
  } catch {
    return lookupPath
  }
  const replacement = state?.replacement
  const selecting = request.selection?.operation === 'resolve' &&
    request.selection.record_id === state?.request?.record_id
  const recovering = ['review_candidate', 'load_results'].includes(request.command)
  if (replacement?.token && (selecting || recovering)) {
    const accepted = await confirm(replacement)
    const hasConflictingEdits = archive.changeStack.some(affectsSelection)
    const command = accepted && !hasConflictingEdits ? 'confirm_replacement' : 'cancel_replacement'
    await api.post(`entries/${entryId}/edit`, {changes: [
      {path: `${lookupPath}/replacement_token`, action: 'upsert', new_value: replacement.token},
      {path: `${lookupPath}/${command}`, action: 'upsert', new_value: true},
    ]})
    if (accepted && hasConflictingEdits) {
      throw new Error('Save your Book, reading status, or pages edits before choosing a candidate again.')
    }
    if (!accepted) return lookupPath
    state = await readActionState(api, entryId)
  }
  return destination(state, request)
}

// GUI 2.0.1's ActionEditQuantity raw PUT can omit unloaded subsections.
// The native edit endpoint applies only explicit changes to the complete raw file.
export async function saveMetadataAction(api, archive, serialize, confirm = askToReplace) {
  const data = archive.getValue('data')
  if (serialize({m_def: data?.m_def})?.m_def !== readingSchema) return false
  let selected
  try {
    selected = requestedCommands(data.metadata_lookup, data.book)
  } finally {
    // Native action fields live outside the change stack. A refetch can keep
    // their true value when the same array slot changes from work to edition.
    // Consume UI triggers immediately, independently of server-side receipts.
    resetButtonFlags(archive, data.metadata_lookup, data.book)
  }
  if (!selected.length) return false
  if (selected.length !== 1) throw new Error('Use one metadata action at a time.')
  if (pending.has(archive)) throw new Error('Wait for the current metadata action to finish.')
  const request = selected[0]
  const isSelection = request.selection?.operation === 'resolve' || request.command === 'review_candidate' ||
    request.command === 'load_results' || request.command === 'apply_classification'
  const pendingEdits = [...archive.changeStack]
  if (isSelection && pendingEdits.some(affectsSelection)) {
    throw new Error('Save your Book edits or changes to status, pages, or series before loading a selection.')
  }
  const changes = (isSelection ? [] : pendingEdits).map(({path, action, new_value}) => ({
    path,
    action,
    new_value: serialize(Array.isArray(new_value) ? new_value.filter(value => value !== undefined) : new_value),
  }))
  // Archive edits can update an existing change object in place. Identity and
  // stack length alone cannot tell whether the user typed a newer value.
  const submittedSnapshot = JSON.stringify(changes)
  if (['find_candidates', 'find_broad_candidates'].includes(request.command) && !data.metadata_lookup?.query_title && data.book?.title &&
      !changes.some(change => change.path === `${lookupPath}/query_title`)) {
    changes.push({path: `${lookupPath}/query_title`, action: 'upsert', new_value: data.book.title})
  }
  if (request.selection) changes.push({path: `${lookupPath}/selection`, action: 'upsert', new_value: request.selection})
  if (request.suggestionId) changes.push({path: `${lookupPath}/classification_choice`, action: 'upsert', new_value: request.suggestionId})
  changes.push({path: `${lookupPath}/${request.command}`, action: 'upsert', new_value: true})
  pending.add(archive)
  try {
    const entryId = encodeURIComponent(archive.entry.entry_id)
    await api.post(`entries/${entryId}/edit`, {changes, client_reading_month: localReadingMonth()})
    const navigation = await finishAction(api, entryId, request, confirm, archive)
    // Waiting for the action can take 25 seconds. Keep edits made in that time
    // available for Save, rather than clearing them when this request finishes.
    const currentSnapshot = JSON.stringify(archive.changeStack.map(({path, action, new_value}) => ({
      path, action,
      new_value: serialize(Array.isArray(new_value) ? new_value.filter(value => value !== undefined) : new_value),
    })))
    if (currentSnapshot === submittedSnapshot) {
      archive.clearChangeStack()
      return navigation ? {navigation} : true
    }
  } finally {
    pending.delete(archive)
  }
  return true
}
