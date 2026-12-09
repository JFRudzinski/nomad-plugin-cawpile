const schema = 'nomad_plugin_cawpile.schema_packages.schema_package.BookReading'
const commands = ['find_candidates', 'show_editions', 'review_candidate', 'load_results', 'refresh_preview', 'apply_changes']

// GUI 2.0.1's ActionEditQuantity raw PUT can omit unloaded subsections.
// The native edit endpoint applies only explicit changes to the complete raw file.
export async function saveMetadataAction(api, archive, serialize) {
  const data = archive.getValue('data')
  if (serialize({m_def: data?.m_def})?.m_def !== schema) return false
  const selected = commands.filter(command => data.metadata_lookup?.[command] === true)
  if (!selected.length) return false
  if (selected.length !== 1) throw new Error('Use one metadata action at a time.')
  const changes = archive.changeStack.map(({path, action, new_value}) => ({
    path,
    action,
    new_value: serialize(Array.isArray(new_value) ? new_value.filter(value => value !== undefined) : new_value),
  }))
  changes.push({path: `data/metadata_lookup/${selected[0]}`, action: 'upsert', new_value: true})
  await api.post(`entries/${encodeURIComponent(archive.entry.entry_id)}/edit`, {changes})
  return true
}
