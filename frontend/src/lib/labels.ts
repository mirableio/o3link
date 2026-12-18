import type { MailLabels, Row } from './api'

const standard = ['INBOX', 'SNOOZED', 'IMPORTANT']
export function labelOption(id: string, prefs: MailLabels) {
  const custom = id.startsWith('Label_')
  const name = custom
    ? prefs.names[id]
    : id
        .replace(/^CATEGORY_/, '')
        .toLowerCase()
        .replaceAll('_', ' ')
        .replace(/^./, (s) => s.toUpperCase())
  const initial = custom || standard.includes(id)
  return { id, custom, name, initial, visible: prefs.visibility[id] ?? initial }
}

export function labelOptions(prefs: MailLabels) {
  return [...new Set([...standard, ...Object.keys(prefs.names)])]
    .filter((id) => !['SPAM', 'TRASH', 'DRAFT'].includes(id))
    .map((id) => labelOption(id, prefs))
    .sort(
      (a, b) =>
        Number(b.initial) - Number(a.initial) ||
        Number(a.custom) - Number(b.custom) ||
        a.name.localeCompare(b.name),
    )
}

export function conversationLabels(row: Row, prefs: MailLabels) {
  if (!prefs) return []
  const ids = row.label_ids.filter((id) => !['INBOX', 'SNOOZED', 'UNREAD'].includes(id))
  if (row.in_inbox) ids.unshift('INBOX')
  else if (row.snoozed) ids.unshift('SNOOZED')
  if (row.unread_count) ids.push('UNREAD')
  return ids
    .map((id) => labelOption(id, prefs))
    .filter((l) => l.visible && l.name)
    .sort(
      (a, b) =>
        Number(a.custom) - Number(b.custom) ||
        Number(b.id === 'INBOX' || b.id === 'SNOOZED') - Number(a.id === 'INBOX' || a.id === 'SNOOZED') ||
        a.name.localeCompare(b.name),
    )
}
