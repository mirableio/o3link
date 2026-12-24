export type Project = {
  category?: string
  slug: string
  id: string
  name: string
  color: string
  icon: string
  gmail_query: string
}
export type Track = { slug: string; id: string; name: string; color: string; project_id: string }
export type Task = {
  id: string
  source: string
  external_id: string
  title: string
  url: string
  project_id: string
}
export type Account = {
  photo_id?: string | null
  photos_synced_at: number | null
  photos_syncing: boolean
  photos_error: string | null
  photo_count: number
  writable: boolean
  id: string
  email: string
  last_sync_at: number
  syncing: boolean
  error: string
}
export type Status = {
  configured: boolean
  project: string
  alerts: boolean
  latest_due: number | null
  accounts: Account[]
  due: number
  revision: number
}
export type Row = {
  slug: string
  history_id: string
  message_ids: string[]
  in_inbox: boolean
  id: string
  project_id: string | null
  project_manually_assigned: boolean
  track_id: string | null
  account_id: string
  title: string
  personal_title: string | null
  original_subject: string
  priority: number | null
  notes: string
  task_ids: string[]
  links: { url: string; title: string }[]
  participants: string[]
  sender_addresses: string[]
  unread_senders: string[]
  last_sender: string | null
  sender_icon: string | null
  reminder: { purpose: string; due_at: number } | null
  reply_later_since: number | null
  waiting_since: number | null
  response_received: boolean
  label_ids: string[]
  labels: string[]
  kind: string
  google_calendar: boolean
  gmail_url: string
  snoozed: boolean
  unread_count: number
  message_count: number
  last_message_at: number
  last_sent_at: number
  has_attachments: boolean
  unavailable_at: number
}
export type RichNode =
  | string
  | {
      tag: string
      children: RichNode[]
      href?: string
      src?: string
      alt?: string
      width?: number
      center?: boolean
      dir?: 'ltr' | 'rtl' | 'auto'
      colspan?: number
      rowspan?: number
    }
type Recipient = { name: string; email: string; mine?: boolean }
export type Message = {
  activity?: { verb: string; url: string; nodes: RichNode[] } | null
  slug: string
  photo_id?: string | null
  rich?: RichNode[] | null
  id: string
  name: string
  email: string
  subject: string
  recipients: Record<string, Recipient[]>
  added_recipients: Recipient[]
  at: number
  mine: boolean
  unread: boolean
  starred: boolean
  labels: string[]
  files: { name: string; size: number }[]
  body: string
  quote: string
  quote_rich?: RichNode[] | null
  signature_rich?: RichNode[] | null
  signature: string
  html: string
  use_layout?: boolean
  event: null | {
    title: string
    start: string
    end: string
    location: string
    conference?: string
    organizer: string
    description: string
    status: string
    attendees: string[]
    method?: string
    response?: string
    people?: { email: string; name: string }[]
  }
}
export type Detail = { complete: boolean; pending: boolean; row: Row; messages: Message[]; warning: string }
export type MailLabels = { names: Record<string, string>; visibility: Record<string, boolean> }
export type ImagePrefs = { mode: 'always' | 'ask' | 'trusted'; trusted: string[] }
export function showImages(prefs: ImagePrefs | undefined, sender: string) {
  if (!prefs || prefs.mode === 'always') return true
  const address = sender.trim().toLowerCase()
  const domain = address.split('@')
  return (
    prefs.mode === 'trusted' &&
    domain.length === 2 &&
    (prefs.trusted.includes(address) || prefs.trusted.includes(domain[1]))
  )
}
export type Workspace = {
  offset?: number
  filter_ids: { project: string; track: string }
  mail_labels: Record<string, MailLabels>
  projects: Project[]
  tracks: Track[]
  tasks: Task[]
  items: Row[]
  outside: Row[]
  sidebar: Record<string, number>
  unread_projects: Record<string, { total: number }>
  unread_tracks: Record<string, number>
  tabs: Record<string, number>
  settings: {
    all_icon: string
    unsorted_icon: string
    read_on_open: boolean
    split?: boolean
    sender_views: Record<string, 'Original' | 'Reader' | 'Plain'>
    zoom: Record<string, number>
    images: ImagePrefs
  }
}
export type Filters = Record<string, string>
export type Open = (e: MouseEvent, kind: string, row?: Row, track?: Track, mid?: string) => void
export type Save = (r: Row, values: Record<string, unknown>) => Promise<void>
export const levels = ['No priority', 'Low', 'Medium', 'High']
export const date = (n: number) =>
  new Date(n).toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    year: new Date(n).getFullYear() === new Date().getFullYear() ? undefined : 'numeric',
  })
export const time = (n: number) =>
  new Date(n).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })
export function elapsed(ms: number) {
  const d = ms / 86400000
  if (d < 1 / 1440) return 'just now'
  const [n, unit] =
    d >= 365
      ? [Math.floor(d / 365), 'year']
      : d >= 31
        ? [Math.floor(d / 30.44), 'month']
        : d >= 1
          ? [Math.floor(d), 'day']
          : d >= 1 / 24
            ? [Math.floor(d * 24), 'hour']
            : [Math.floor(d * 1440), 'minute']
  return n + ' ' + unit + (n === 1 ? '' : 's')
}
export async function api<T = void>(
  path: string,
  data?: unknown,
  method = data === undefined ? 'GET' : 'POST',
): Promise<T> {
  const res = await fetch('/api/' + path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  })
  if (!res.ok) {
    const info = await res.json().catch(() => ({}))
    throw new Error(typeof info.detail === 'string' ? info.detail : 'Request failed (' + res.status + ')')
  }
  return res.json()
}
export const palette = [
  ['Teal', '#218675', '#e0f3ed', '#155c50'],
  ['Violet', '#8860ca', '#f0e9fc', '#654098'],
  ['Amber', '#d49631', '#fdf0d7', '#88550d'],
  ['Blue', '#4583d2', '#e5effd', '#2b5891'],
  ['Rose', '#cc6181', '#fce7ef', '#993755'],
  ['Olive', '#82983d', '#edf2da', '#526322'],
  ['Orange', '#d97036', '#ffecde', '#98441a'],
  ['Slate', '#84919e', '#edf0f3', '#475566'],
]
// Persisted indices 0–7 belong to the original palette. Display order is independent.
palette.push(
  ['Berry', '#ab3461', '#fbe4ed', '#8b2452'],
  ['Pink', '#d83b82', '#fce7f2', '#9b265f'],
  ['Coral', '#e87970', '#fce9e6', '#91382e'],
  ['Red', '#c93838', '#fbe6e6', '#962525'],
  ['Rust', '#c95633', '#fae7de', '#90351c'],
  ['Apricot', '#eb9048', '#ffeddb', '#8e4917'],
  ['Gold', '#e4b83c', '#fff3c9', '#725508'],
  ['Lemon', '#c5c842', '#f5f6d2', '#565911'],
  ['Leaf', '#64a74d', '#eaf6de', '#386628'],
  ['Forest', '#23774e', '#e2f1e7', '#205837'],
  ['Mint', '#3baf88', '#def6eb', '#196046'],
  ['Cyan', '#259cc5', '#dff4fa', '#185775'],
  ['Periwinkle', '#7c85ca', '#ebeefe', '#404c8d'],
  ['Indigo', '#505daf', '#e7ebfd', '#354186'],
  ['Lilac', '#ae8dd8', '#f3eafd', '#65428c'],
  ['Plum', '#934298', '#f6e5f6', '#79317d'],
  ['Walnut', '#916452', '#f5eae4', '#704636'],
  ['Graphite', '#59636d', '#eaecee', '#374149'],
  ['Sand', '#a99782', '#f4eee7', '#665037'],
)
export const swatchOrder = [
  8, 9, 4, 10, 11, 12, 6, 13, 2, 14, 15, 5, 16, 17, 18, 0, 19, 3, 20, 21, 22, 1, 23, 24, 25, 7, 26,
]
export function tint(t: Track) {
  const [, dot, bg, ink] = palette.find((x) => x[1] === t.color) ?? palette[0]
  return '--dot:' + dot + ';--tint:' + bg + ';--ink:' + ink
}

export type GmailAction = 'read' | 'unread' | 'archive' | 'inbox' | 'unread_from' | 'undo'
export type Write = (r: Row, action: GmailAction, mid?: string, token?: string) => Promise<void>
