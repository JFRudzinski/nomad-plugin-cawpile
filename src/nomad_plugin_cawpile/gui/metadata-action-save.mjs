const schema = 'nomad_plugin_cawpile.schema_packages.schema_package.BookReading'
const commands = ['open_options', 'find_candidates', 'find_broad_candidates', 'show_editions', 'next_editions', 'previous_editions', 'review_candidate', 'load_results', 'refresh_preview', 'apply_changes']
const pending = new WeakSet()

const lookupPath = 'data/metadata_lookup'
const optionCommands = ['find_candidates', 'show_editions', 'load_results', 'refresh_preview']
const candidateCommands = ['choose_book', 'choose_edition', 'review_work']
const candidateCollections = ['book_candidates', 'edition_candidates', 'candidates']

function resetButtonFlags(archive, state) {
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
}

export function searchTitleDefault(value, archive, path) {
  if (path === `${lookupPath}/query_title` && (value === undefined || value === null || value === '')) {
    return archive.getValue('data/book/title') || ''
  }
  return value
}

function requestedCommands(state) {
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
  return requests
}

async function destination(api, entryId, request) {
  const parent = lookupPath
  if (request.command === 'open_options') return `${parent}/more_options`
  try {
    const response = await api.post(`entries/${entryId}/archive/query`, {required: {data: {metadata_lookup: {
      workflow_status: '*', workflow_id: '*', filled_workflow_id: '*', request: '*', edition_candidates: '*',
    }}}})
    const state = response?.data?.archive?.data?.metadata_lookup
    if (state?.workflow_status === 'COMPLETED' && state.request?.operation === 'resolve' &&
        state.workflow_id && state.filled_workflow_id === state.workflow_id &&
        (!request.selection || state.request.record_id === request.selection.record_id)) {
      return 'data/book'
    }
    if (state?.workflow_status === 'COMPLETED' && state.request?.operation === 'editions' && state.edition_candidates?.length &&
        (!request.selection || state.request.record_id === request.selection.record_id)) {
      return `${parent}/edition_candidates/0`
    }
  } catch {
    // The edit has succeeded. The normal archive refetch can show its status
    // and recovery controls even if this extra navigation read was interrupted.
  }
  return parent
}

// GUI 2.0.1's ActionEditQuantity raw PUT can omit unloaded subsections.
// The native edit endpoint applies only explicit changes to the complete raw file.
export async function saveMetadataAction(api, archive, serialize) {
  const data = archive.getValue('data')
  if (serialize({m_def: data?.m_def})?.m_def !== schema) return false
  let selected
  try {
    selected = requestedCommands(data.metadata_lookup)
  } finally {
    // Native action fields live outside the change stack. A refetch can keep
    // their true value when the same array slot changes from work to edition.
    // Consume UI triggers immediately, independently of server-side receipts.
    resetButtonFlags(archive, data.metadata_lookup)
  }
  if (!selected.length) return false
  if (selected.length !== 1) throw new Error('Use one metadata action at a time.')
  if (pending.has(archive)) throw new Error('Wait for the current metadata action to finish.')
  const request = selected[0]
  const submitted = [...archive.changeStack]
  const changes = submitted.map(({path, action, new_value}) => ({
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
  changes.push({path: `${lookupPath}/${request.command}`, action: 'upsert', new_value: true})
  pending.add(archive)
  try {
    await api.post(`entries/${encodeURIComponent(archive.entry.entry_id)}/edit`, {changes})
    const navigation = request.navigate ? await destination(api, encodeURIComponent(archive.entry.entry_id), request) : undefined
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
