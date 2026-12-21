const schema = 'nomad_plugin_cawpile.schema_packages.schema_package.BookReading'
const commands = ['find_candidates', 'show_editions', 'review_candidate', 'load_results', 'refresh_preview', 'apply_changes']
const pending = new WeakSet()

export function candidateLabel(candidate, index) {
  return candidate?.label || `${index + 1}. ${candidate?.title || 'Book candidate'}`
}

// GUI 2.0.1's ActionEditQuantity raw PUT can omit unloaded subsections.
// The native edit endpoint applies only explicit changes to the complete raw file.
export async function saveMetadataAction(api, archive, serialize) {
  const data = archive.getValue('data')
  if (serialize({m_def: data?.m_def})?.m_def !== schema) return false
  const selected = commands.filter(command => data.metadata_lookup?.[command] === true)
  if (!selected.length) return false
  if (selected.length !== 1) throw new Error('Use one metadata action at a time.')
  if (pending.has(archive)) throw new Error('Wait for the current metadata action to finish.')
  const submitted = [...archive.changeStack]
  const changes = submitted.map(({path, action, new_value}) => ({
    path,
    action,
    new_value: serialize(Array.isArray(new_value) ? new_value.filter(value => value !== undefined) : new_value),
  }))
  changes.push({path: `data/metadata_lookup/${selected[0]}`, action: 'upsert', new_value: true})
  pending.add(archive)
  try {
    await api.post(`entries/${encodeURIComponent(archive.entry.entry_id)}/edit`, {changes})
    // Waiting for the action can take 25 seconds. Keep edits made in that time
    // available for Save, rather than clearing them when this request finishes.
    if (archive.changeStack.length === submitted.length && submitted.every((change, index) => archive.changeStack[index] === change)) {
      archive.clearChangeStack()
    }
  } finally {
    pending.delete(archive)
  }
  return true
}
