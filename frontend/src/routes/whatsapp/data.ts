import type { Project } from '../../lib/api'
export type Chat = {
  jid: string
  slug: string
  broadcasts?: { jid: string; slug: string; ids: string[] }[]
  desktop_read?: boolean
  edit_jid?: string
  desktop_mode: 'direct' | 'search' | null
  name: string
  profile: string
  avatar: string
  title: string
  group: boolean
  at: string
  pinned: boolean
  muted: boolean
  archived: boolean
  unread: number
  notes: string
  project_id: string | null
  preview: string
}
export type LinkPreview = {
  url: string
  title: string
  description: string
  jpeg?: string
  width?: number
  height?: number
}
export type Message = {
  id: string
  chat: string
  at: string
  reaction_to: string
  emoji: string
  reactor: string
  mine: boolean
  edited: boolean
  sticker: boolean
  buttons: { label: string; url: string | null }[]
  forwarded: boolean
  sender: string
  sender_profile: string
  sender_label: string
  sender_phone: string
  text: string
  link_preview?: LinkPreview | null
  mention_parts: string[] | null
  quote: string
  quoted_by: string
  quoted_profile: string
  quoted_phone: string
  quote_id: string
  kind: string
  version_of?: string
  available: boolean
  filename: string
  eligible: boolean
}
export type Page = { items: Message[]; cursor: string }
export type Index = {
  store: string
  checkpoint: string
  changes: Record<string, string[]> | null
  items: Chat[]
  connected: boolean
  desktop_unavailable: boolean
  stars: { chat: string; id: string }[]
  projects: Project[]
  icons: Record<string, string>
}
export const path = (action: string, store: string, params: Record<string, string> = {}) =>
  'whatsapp/' + action + '?' + new URLSearchParams({ store, ...params })
export const clock = (s: string) =>
  new Date(s).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })
export const date = (s: string) => new Date(s).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
export const when = (s: string) =>
  !s ? '' : new Date(s).toDateString() === new Date().toDateString() ? clock(s) : date(s)
export const preview = (m: Message) =>
  m.text ||
  (m.sticker ? 'Sticker' : m.filename) ||
  ({ image: 'Photo', audio: 'Voice note', pdf: 'PDF', video: 'Video' } as Record<string, string>)[m.kind] ||
  'Attachment'
export const title = (x: Chat) => x.title || x.name
export const queues = new Map<string, Promise<void>>()

// Resolve after merging pages, since a reaction may arrive long after its message.
export function reactionsFor(messages: Message[]) {
  const latest = new Map<string, Map<string, Message>>()
  for (const m of messages) {
    if (!m.reaction_to) continue
    const senders = latest.get(m.reaction_to) ?? new Map<string, Message>()
    if (m.emoji) senders.set(m.reactor, m)
    else senders.delete(m.reactor)
    latest.set(m.reaction_to, senders)
  }
  const badges = new Map<string, Map<string, string[]>>()
  for (const [id, senders] of latest) {
    const emojis = new Map<string, string[]>()
    for (const m of senders.values()) {
      emojis.set(m.emoji, [...(emojis.get(m.emoji) ?? []), m.sender])
    }
    if (emojis.size) badges.set(id, emojis)
  }
  return { latest, badges }
}
