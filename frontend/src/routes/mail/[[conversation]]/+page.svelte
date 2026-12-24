<script lang="ts">
  import { MediaQuery } from 'svelte/reactivity'
  import SenderNames from '../../../lib/SenderNames.svelte'
  import { projectGroups } from '../../../lib/projectGroups'
  import SidebarResize from '../../../lib/SidebarResize.svelte'
  import SidebarCount, { inboxHint } from '../../../lib/SidebarCount.svelte'
  import ProjectRows from '../../../lib/ProjectRows.svelte'
  import SourceSwitch from '../../../lib/SourceSwitch.svelte'
  import { projectIcon } from '../../../lib/projectIcons'
  import { page } from '$app/state'
  import { goto } from '$app/navigation'
  import { onMount, untrack, tick } from 'svelte'
  import {
    CircleHelp,
    ChevronRight,
    LayoutGrid,
    Plus,
    Settings,
    Search,
    RefreshCw,
    ArrowDown,
    ArrowUp,
    List,
    Columns2,
    SlidersHorizontal,
    Ellipsis,
    Flag,
    Paperclip,
    CalendarDays,
    Bell,
    Clock3,
    Hourglass,
    Moon,
    X,
    Menu,
  } from '@lucide/svelte'
  import {
    api,
    levels,
    date,
    time,
    tint,
    type Workspace,
    type Status,
    type Row,
    type Filters,
    type Track,
    type Detail,
    type Open,
    type Save,
    type Write,
    type GmailAction,
  } from '../../../lib/api'
  import Popup from '../../../lib/Popup.svelte'
  import Commands, { type Command } from '../../../lib/Commands.svelte'
  import { conversationLabels } from '../../../lib/labels'
  import Reader from '../../../lib/Reader.svelte'
  let data = $state<Workspace>(),
    status = $state<Status>(),
    detail = $state<Detail>(),
    error = $state(''),
    readerError = $state('')
  const viewNames = {
    inbox: 'Inbox',
    'reply-later': 'Reply later',
    waiting: 'Waiting',
    reminders: 'Reminders',
    snoozed: 'Snoozed',
    workspace: 'All mail',
  }
  const views = Object.values(viewNames)
  // Translate between URL slugs and the view names used by the UI and API.
  function listQuery(params: URLSearchParams, external = false) {
    const name = params.get('view')
    if (name) {
      const match = Object.entries(viewNames).find(([key, label]) => (external ? label : key) === name)
      if (!match || match[1] === (params.get('q') ? 'All mail' : 'Inbox')) params.delete('view')
      else params.set('view', external ? match[0] : match[1])
    }
    return params.size ? '?' + params : ''
  }
  type Origin = { query: string; scroll: number }
  let loadedQuery = $state<string>()
  let standalone = $state<{ slug: string; query: string }>()
  const navigation = $derived(page.state as { mailOrigin?: Origin; searchReturn?: string })
  let origin = $derived(navigation.mailOrigin)

  const splitView = $derived(!!data?.settings.split)
  let currentSlug = $derived(page.params.conversation?.toLowerCase() ?? ''),
    scopeQuery = $derived(
      currentSlug
        ? (origin?.query ?? (standalone?.slug === currentSlug ? standalone.query : undefined))
        : listQuery(new URLSearchParams(page.url.search)),
    ),
    query = $derived(scopeQuery ?? ''),
    f = $derived<Filters>({
      ...Object.fromEntries(new URLSearchParams(query)),
      ...(loadedQuery === query ? data?.filter_ids : {}),
    }),
    view = $derived(f.view || (f.q ? 'All mail' : 'Inbox'))
  let search = $state(''),
    searchBox = $state<HTMLInputElement>(),
    list = $state<HTMLDivElement>(),
    drawer = $state(false),
    now = $state(Date.now())
  let popup = $state<{
    x: number
    y: number
    kind: string
    r?: Row
    track?: Track
    mid?: string
    hover?: HTMLElement
  }>()
  let remote = $state<Row[]>([]),
    tokens = $state<Record<string, string>>({}),
    pages = new Map<string, number>(),
    busy = $state<Record<string, string>>({}),
    local = $state<Row[]>([])
  const mailbox = $derived(!!f.q && !f.task && !f.flags && !f.priority && view === 'All mail')
  const searchTrack = $derived(data?.tracks.find((t) => t.id === f.track))
  const searchProject = $derived(f.project || searchTrack?.project_id || '')
  const matches = $derived.by(() => {
    if (mailbox && loadedQuery !== query) return { visible: [] as Row[], sameProject: 0, elsewhere: 0 }
    if (!mailbox) return { visible: local, sameProject: 0, elsewhere: 0 }
    const rows = new Map(local.map((row) => [row.id, row]))
    for (const row of remote) if (!rows.has(row.id)) rows.set(row.id, row)
    const visible: Row[] = []
    let sameProject = 0,
      elsewhere = 0
    for (const row of rows.values()) {
      if (searchProject && (row.project_id || 'unsorted') !== searchProject) elsewhere++
      else if (f.track && row.track_id !== f.track) sameProject++
      else visible.push(row)
    }
    return { visible, sameProject, elsewhere }
  })
  const pageSize = 50
  const depths = new Map<string, number>()
  let depth = $state(pageSize)
  let sentinel = $state<HTMLDivElement>()
  let fetching = $state(false)
  let progress = $state('')
  let pageError = $state(false)
  const items = $derived(mailbox ? matches.visible.slice(0, depth) : matches.visible)
  const total = $derived(mailbox ? matches.visible.length : (data?.tabs[view] ?? 0))
  const hasMore = $derived(loadedQuery === query && items.length < total)

  let classifying = $state(0)
  const incomplete = $derived(!status || status.accounts.some((a) => tokens[a.id] !== 'done'))
  const suffix = $derived(incomplete || (classifying && searchProject) ? '+' : '')
  let flags = $derived((f.flags || '').split(',').filter(Boolean))
  let current = $derived(items.findIndex((x) => x.slug === currentSlug))
  // An open conversation can drop out of Unread while the reader stays open.
  let anchor = $state({ slug: '', index: 0 })
  $effect(() => {
    if (current >= 0) anchor = { slug: currentSlug, index: current }
  })
  let removed = $derived(
    current < 0 && !!currentSlug && anchor.slug === currentSlug && flags.includes('Unread'),
  )
  let previousRow = $derived(items[(removed ? anchor.index : current) - 1])
  let nextRow = $derived(items[removed ? anchor.index : current + 1])

  const small = new MediaQuery('(max-width: 980px)')
  let collapsed = $state(false),
    searching = $state(false)
  let unsorted = $derived({
    id: 'unsorted',
    slug: 'unsorted',
    name: 'Unsorted',
    icon: data?.settings.unsorted_icon || '➕',
  })
  let allProjects = $derived({
    id: '',
    slug: 'all',
    name: 'All projects',
    icon: data?.settings.all_icon || '📥',
  })
  let projects = $derived([allProjects, unsorted, ...(data?.projects ?? [])])
  const projectName = $derived(projects.find((p) => p.id === searchProject)?.name)
  const scopeName = $derived(searchTrack?.name || projectName || 'All projects')
  let opened = $derived(currentSlug && detail?.row.slug === currentSlug ? detail.row : undefined)
  let context = $derived(
    projects.find((p) => p.id === (opened ? opened.project_id || 'unsorted' : f.project || '')) ??
      allProjects,
  )
  let contextTrack = $derived(data?.tracks.find((t) => t.id === (opened ? opened.track_id : f.track)))
  let account = $derived(status?.accounts[0])
  async function changeIcon(id: string, icon: string) {
    if (!id || id === 'unsorted') await api('settings', { [id ? 'unsorted_icon' : 'all_icon']: icon })
    else await api('projects', { id, icon })
    await refresh()
  }
  async function focusSearch() {
    searching = true
    await tick()
    searchBox?.focus()
    searchBox?.select()
  }
  $effect(() => {
    if (!small.current) drawer = false
  })
  const scrolls = new Map<string, number>()
  let submitted = ''
  let request = 0,
    session = 0,
    readId = 0
  async function refresh(append = false) {
    if (scopeQuery === undefined) return
    const key = ++request,
      scope = query
    const params = new URLSearchParams(scope)
    const offset = append ? items.length : 0
    params.set('limit', String(append ? pageSize : depth))
    if (offset) {
      params.set('offset', String(offset))
      params.set('after', items[offset - 1].slug)
    } else if (currentSlug) params.set('through', currentSlug)
    fetching = true
    pageError = false
    progress = ''
    const timer = setTimeout(() => {
      if (key === request && (append || loadedQuery !== scope))
        progress = append ? 'Loading more conversations…' : 'Loading conversations…'
    }, 250)
    try {
      const next = await api<Workspace>('conversations?' + params)
      if (key !== request || scope !== query) return
      if (next.offset) next.items = [...local, ...next.items]
      data = next
      loadedQuery = scope
      error = ''
      local = mailbox ? [...next.items, ...next.outside] : next.items
      if (!mailbox) {
        depth = Math.max(pageSize, Math.ceil(local.length / pageSize) * pageSize)
        depths.set(scope, depth)
      }
    } catch (e) {
      if (key !== request || scope !== query) return
      if (append) pageError = true
      else error = (e as Error).message
    } finally {
      clearTimeout(timer)
      if (key === request) {
        fetching = false
        progress = ''
      }
    }
  }
  let pendingPage: Promise<void> | undefined
  function loadMore() {
    if (!hasMore || fetching) return pendingPage
    if (mailbox) {
      depth += pageSize
      depths.set(query, depth)
      return
    }
    return (pendingPage = refresh(true))
  }
  $effect(() => {
    if (!list || !sentinel || fetching || pageError || !hasMore) return
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) void loadMore()
      },
      { root: list, rootMargin: '0px 0px 840px' },
    )
    observer.observe(sentinel)
    return () => observer.disconnect()
  })
  $effect(() => {
    if (current >= 0 && current >= items.length - 15 && hasMore && !fetching && !pageError) untrack(loadMore)
  })
  async function advance() {
    const slug = currentSlug,
      scope = query
    if (!nextRow && hasMore) await loadMore()
    if (slug === currentSlug && scope === query && nextRow) nav({}, nextRow.slug)
  }
  async function read(slug: string) {
    const request = ++readId
    readerError = ''
    if (detail?.row.slug !== slug) detail = undefined
    if (!slug) return
    try {
      const next = await api<Detail>('mail/' + encodeURIComponent(slug) + '?cached_only=true')
      if (request !== readId || slug !== currentSlug) return
      // A pasted link has no originating list. Freeze its initial scope even if
      // the conversation is later archived or reassigned while it is open.
      if (scopeQuery === undefined) {
        const params = new URLSearchParams({ project: next.row.project_id || 'unsorted' })
        if (!next.row.in_inbox) params.set('view', 'All mail')
        standalone = { slug, query: '?' + params }
      }
      // A background refresh should never replace readable mail with placeholders.
      if (!next.pending || !detail?.complete) detail = next
      if (next.pending) {
        const full = await api<Detail>('mail/' + encodeURIComponent(slug))
        if (request !== readId || slug !== currentSlug) return
        if (detail?.complete && !full.complete && full.warning) detail.warning = full.warning
        else detail = full
      }
    } catch (e) {
      if (request === readId) {
        if (scopeQuery === undefined) standalone = { slug, query: '' }
        readerError = (e as Error).message
        if (detail?.pending) {
          detail.warning = readerError
          detail.pending = false
        }
      }
    }
  }
  function notifyDue(next: Status) {
    if (
      !next.alerts ||
      !next.latest_due ||
      !('Notification' in window) ||
      Notification.permission !== 'granted'
    )
      return
    const mark = String(next.latest_due)
    if (Number(sessionStorage.getItem('notifiedDue')) >= next.latest_due) return
    try {
      const notice = new Notification('o3link', {
        body: next.due === 1 ? '1 reminder due' : next.due + ' reminders due',
        tag: 'o3link-due',
      })
      notice.onclick = () => {
        window.focus()
        nav({ view: 'Reminders' }, '', true)
        notice.close()
      }
      sessionStorage.setItem('notifiedDue', mark)
    } catch {
      /* The in-app due count is always available. */
    }
  }
  async function poll(onFocus = false) {
    now = Date.now()
    try {
      const next = await api<Status>('status')
      if (onFocus) {
        for (const a of next.accounts) {
          if (!a.syncing && !a.error && Date.now() - (a.last_sync_at || 0) >= 15_000)
            await api('sync?account=' + encodeURIComponent(a.id), {})
        }
      }
      const changed = error || (status && next.revision !== status.revision)
      const aid = detail?.row.account_id
      const photosChanged =
        aid &&
        status &&
        status.accounts.find((a) => a.id === aid)?.photos_synced_at !==
          next.accounts.find((a) => a.id === aid)?.photos_synced_at
      status = next
      notifyDue(next)
      if (changed) await refresh()
      if (
        currentSlug &&
        detail &&
        !detail.pending &&
        (photosChanged ||
          (changed && data?.items.find((x) => x.slug === currentSlug)?.history_id !== detail.row.history_id))
      )
        void read(currentSlug)
    } catch {
      error = 'Local server unavailable. Start o3link to reconnect.'
    }
  }
  onMount(() => {
    void poll()
    const onFocus = () => void poll(true)
    window.addEventListener('focus', onFocus)
    const t = setInterval(poll, 7000)
    return () => {
      clearInterval(t)
      window.removeEventListener('focus', onFocus)
      document.body.classList.remove('reading', 'split')
    }
  })
  $effect(() => {
    document.body.classList.toggle('reading', !!currentSlug)
    document.body.classList.toggle('split', splitView)
  })
  $effect(() => {
    const slug = currentSlug
    untrack(() => {
      popup = undefined
      opening = slug
      void read(slug)
    })
  })
  $effect(() => {
    const slug = currentSlug,
      saved = origin,
      element = list,
      key = query
    if (saved && slug) scrolls.set(key, saved.scroll)
    if (element && loadedQuery === key && (!slug || splitView)) {
      const top = scrolls.get(key) ?? 0
      void tick().then(() => {
        if (query === key && currentSlug === slug) element.scrollTop = top
      })
    }
  })
  $effect(() => {
    const q = scopeQuery
    if (q === undefined) return
    untrack(() => {
      local = []
      loadedQuery = undefined
      depth = depths.get(q) ?? pageSize
      search = new URLSearchParams(q).get('q') || ''
      // Keep fetched Gmail pages across scope changes for the same term.
      if (submitted !== search) {
        submitted = search
        session++
        remote = []
        busy = {}
        tokens = {}
        pages.clear()
        classifying = 0
      }
      void refresh()
    })
  })
  $effect(() => {
    if (!mailbox) return
    for (const a of status?.accounts ?? []) {
      if (!(a.id in busy))
        untrack(() => {
          void more(a.id)
        })
    }
  })
  async function classifySearch(account: string, rows: Row[]) {
    const ids = rows
      .filter((r) => !r.project_id && !r.project_manually_assigned && !r.in_inbox && !r.snoozed)
      .map((r) => r.id)
    if (!ids.length) return
    const n = session
    classifying++
    try {
      const projects = await api<Record<string, string>>(
        'search/classify?' + new URLSearchParams({ account }),
        ids,
      )
      if (n !== session) return
      for (const r of [...remote, ...local, ...(detail ? [detail.row] : [])]) {
        if (projects[r.id] && !r.project_id && !r.project_manually_assigned) r.project_id = projects[r.id]
      }
    } catch {
      // Matching is best effort. Leave results usable and retry on the next search.
    } finally {
      if (n === session) classifying--
    }
  }
  // Recheck the affected mailbox after a label change. Keep the loaded depth
  // and discard older requests that could otherwise reinsert stale matches.
  const searches = new Map<string, number>()
  async function more(id: string, reload = false) {
    const n = session
    const version = (searches.get(id) ?? 0) + 1
    searches.set(id, version)
    const current = () => n === session && version === searches.get(id)
    const depth = reload ? Math.max(1, pages.get(id) ?? 0) : 1
    let pageToken = reload ? '' : tokens[id] || ''
    const fetched: Row[] = []
    if (reload) tokens[id] = ''
    busy[id] = 'Searching…'
    try {
      let loaded = 0
      do {
        const res = await api<{ items: Row[]; next: string }>(
          'search/gmail?' + new URLSearchParams({ q: f.q, account: id, page: pageToken }),
        )
        if (!current()) return
        fetched.push(...res.items)
        pageToken = res.next
        loaded++
      } while (pageToken && loaded < depth)
      if (reload) remote = remote.filter((row) => row.account_id !== id)
      const rows = new Map(remote.map((row) => [row.id, row]))
      for (const row of fetched) rows.set(row.id, row)
      remote = [...rows.values()]
      pages.set(id, (reload ? 0 : (pages.get(id) ?? 0)) + loaded)
      tokens[id] = pageToken || 'done'
      for (let i = 0; i < fetched.length; i += 20) void classifySearch(id, fetched.slice(i, i + 20))
      busy[id] = ''
    } catch {
      if (current()) {
        busy[id] = 'Retry Gmail search'
      }
    }
  }
  function nav(changes: Filters = {}, slug = '', clear = false) {
    if (list && list.clientHeight) scrolls.set(query, list.scrollTop)
    popup = undefined
    drawer = false
    searching = false
    if (slug) {
      const mailOrigin: Origin = { query, scroll: scrolls.get(query) ?? 0 }
      void goto('/mail/' + slug, {
        reset: false,
        state: { mailOrigin, searchReturn: navigation.searchReturn },
        persistState: true,
      })
      return
    }
    const params = new URLSearchParams(clear ? '' : query)
    for (const [k, v] of Object.entries(changes)) v ? params.set(k, v) : params.delete(k)
    const project = data?.projects.find(
      (p) => p.id === params.get('project') || p.slug === params.get('project'),
    )
    if (project) params.set('project', project.slug)
    const track = data?.tracks.find((t) => t.id === params.get('track'))
    if (track)
      params.set(
        'track',
        project && track.project_id === project.id ? track.slug.slice(project.slug.length + 1) : track.slug,
      )
    const searchReturn = params.has('q') ? (f.q ? navigation.searchReturn : query) : undefined
    void goto('/mail' + listQuery(params, true), {
      reset: false,
      state: { searchReturn },
      persistState: true,
    })
  }
  const open: Open = (e, kind, r, track, mid) => {
    e.stopPropagation()
    e.preventDefault()
    const trigger = e.currentTarget as HTMLElement
    if (e.type === 'pointerenter') {
      const timer = setTimeout(() => {
        if (popup || !trigger.isConnected || !trigger.matches(':hover')) return
        const rect = trigger.getBoundingClientRect()
        popup = { kind, r, mid, x: rect.left, y: rect.bottom + 3, hover: trigger }
      }, 250)
      trigger.addEventListener('pointerleave', () => clearTimeout(timer), { once: true })
      return
    }
    const rect = trigger.getBoundingClientRect()
    popup = {
      x: e.type === 'contextmenu' ? e.clientX : rect.left,
      y: e.type === 'contextmenu' ? e.clientY : rect.bottom + 3,
      kind,
      r,
      track,
      mid,
    }
  }
  const save: Save = async (r, values) => {
    const updated = await api<Row>('conversations/' + r.id, values, 'PATCH')
    if (detail?.row.id === r.id) detail.row = updated
    for (const rows of [remote, local]) {
      const i = rows.findIndex((x) => x.id === r.id)
      if (i >= 0) rows[i] = updated
    }
    await refresh()
  }
  // Only navigation creates a new opportunity to mark read. Sync and Undo never do.
  let opening = $state('')
  let visible = $state(false)
  let automatic = $state<Promise<Row | undefined>>()
  onMount(() => {
    visible = !document.hidden
  })
  $effect(() => {
    if (
      !opening ||
      opening !== currentSlug ||
      !data ||
      !status ||
      detail?.row.slug !== currentSlug ||
      detail.pending
    )
      return
    const row = detail.row
    if (
      !data.settings.read_on_open ||
      !detail.complete ||
      detail.warning ||
      row.unavailable_at ||
      !row.unread_count ||
      !status.accounts.some((a) => a.id === row.account_id && a.writable)
    ) {
      opening = ''
      return
    }
    if (!visible || writing || automatic || popup?.r?.id === row.id) return
    const unreadIds = detail.messages.filter((m) => m.unread).map((m) => m.id)
    // Let the reader position the latest unread message before clearing its flags.
    const timer = setTimeout(() => {
      if (opening !== row.slug || document.hidden || writing || automatic) return
      opening = ''
      automatic = send(row, 'read', '', '', true, unreadIds)
      void automatic.finally(() => (automatic = undefined))
    }, 300)
    return () => clearTimeout(timer)
  })
  let writing = $state(false)
  let notice = $state<{ text: string; settings?: boolean; undo?: string; row?: Row }>()
  let timeout: ReturnType<typeof setTimeout>
  function tell(text: string, undo?: string, row?: Row, settings = false) {
    clearTimeout(timeout)
    notice = { text, undo, row, settings }
    timeout = setTimeout(() => (notice = undefined), 10000)
  }
  function undoChange() {
    if (notice?.undo && notice.row) void write(notice.row, 'undo', '', notice.undo)
  }
  function replaceRow(row: Row) {
    if (detail?.row.id === row.id) detail.row = row
    for (const rows of [local, remote]) {
      const i = rows.findIndex((x) => x.id === row.id)
      if (i >= 0) rows[i] = row
    }
  }
  const write: Write = async (r, action, message_id = '', token = '') => {
    if (writing) return
    if (opening === r.slug) opening = ''
    if (!status?.accounts.find((a) => a.id === r.account_id)?.writable) {
      tell('Enable Gmail actions for this account.', undefined, undefined, true)
      return
    }
    // Freeze the targets before waiting. An in-flight read can discover new mail.
    const targets = detail?.row.id === r.id ? detail.messages.map((m) => m.id) : r.message_ids
    writing = true
    try {
      const updated = automatic ? await automatic : undefined
      await send(updated?.id === r.id ? updated : r, action, message_id, token, false, targets)
    } finally {
      writing = false
    }
  }
  async function send(
    r: Row,
    action: GmailAction,
    message_id: string,
    token: string,
    auto: boolean,
    message_ids: string[],
  ): Promise<Row | undefined> {
    const wasOpen = currentSlug === r.slug
    const previous = wasOpen && detail?.row.id === r.id ? detail.messages : undefined
    if (!auto) tell('Updating Gmail…')
    const result = {
      archive: 'Archived',
      inbox: 'Moved to Inbox',
      read: 'Marked as read',
      unread: 'Marked as unread',
      unread_from: 'Marked as unread from here',
      undo: 'Change undone',
    }
    if (action === 'archive' || action === 'inbox') replaceRow({ ...r, in_inbox: action === 'inbox' })
    else if (action !== 'undo') {
      let count = action === 'read' ? 0 : Math.max(1, r.unread_count)
      const unread = new Set(action === 'read' ? [] : r.unread_senders)
      if (previous && detail) {
        const selected = new Set(
          action === 'unread'
            ? message_ids.slice(-1)
            : action === 'unread_from'
              ? message_ids.slice(message_ids.indexOf(message_id))
              : message_ids,
        )
        detail.messages = previous.map((m) => (selected.has(m.id) ? { ...m, unread: action !== 'read' } : m))
        const messages = detail.messages.filter((m) => m.unread)
        count = messages.length
        unread.clear()
        for (const m of messages) {
          const sender = m.mine ? 'me' : m.email
          unread.add(sender)
        }
      } else if (action === 'unread' && r.last_sender) {
        unread.add(r.last_sender)
      }
      replaceRow({ ...r, unread_count: count, unread_senders: [...unread] })
    }
    try {
      const response = await api<{ row: Row | null; undo?: string; pending: boolean }>(
        'conversations/' + r.id + '/gmail',
        { action, message_ids, message_id, token, automatic: auto },
      )
      if (response.row) replaceRow(response.row)
      if (r.account_id in busy && (action === 'archive' || action === 'inbox' || action === 'undo')) {
        void more(r.account_id, true)
      }
      if (!auto)
        tell(
          result[action] + (response.pending ? ' · Refresh pending' : ''),
          response.undo,
          response.row ?? r,
        )
      if (wasOpen && currentSlug === r.slug && action === 'archive') nav()
      else if (
        currentSlug === r.slug &&
        (!auto ||
          response.row?.unread_count ||
          response.row?.message_ids.length !== previous?.length ||
          response.row?.message_ids.some((id, i) => id !== previous?.[i]?.id))
      )
        void read(currentSlug)
      return response.row ?? undefined
    } catch (e) {
      replaceRow(r)
      if (previous && detail?.row.id === r.id) detail.messages = previous
      tell((e as Error).message)
      if (currentSlug === r.slug) void read(currentSlug)
    } finally {
      await refresh()
    }
  }
  let palette: Commands,
    reader = $state<Reader>()
  const modifier =
    typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform) ? '⌘K' : 'Ctrl K'
  function searchMail(term: string) {
    if (!term) return clearSearch()
    const project = searchProject === 'unsorted' ? '' : searchProject
    nav({ q: term, project, track: f.track || '' }, '', true)
  }
  function clearSearch() {
    if (navigation.searchReturn === undefined) return nav({ q: '' })
    nav(Object.fromEntries(new URLSearchParams(navigation.searchReturn)), '', true)
  }
  async function layout(split: boolean) {
    await api('settings', { split })
    await refresh()
  }
  function showOptions(kind: string, r?: Row) {
    popup = { kind, r, x: Math.max(8, innerWidth / 2 - 160), y: Math.max(8, innerHeight * 0.18) }
  }
  let commands = $derived.by(() => {
    const r = detail?.row.slug === currentSlug ? detail.row : undefined
    const next = nextRow,
      prev = previousRow
    const list: Command[] = []
    function add(
      group: string,
      label: string,
      run: Command['run'],
      key?: string,
      available = true,
      keywords = '',
    ) {
      list.push({ group, label, run, key, available, keywords })
    }
    add('Navigation', 'Command palette', () => palette.show(), modifier, false)
    add(
      'Navigation',
      'Search mail',
      () => {
        void focusSearch()
      },
      '/',
    )
    add('Navigation', 'Next conversation', advance, 'J', !!next || (hasMore && (removed || current >= 0)))
    add('Navigation', 'Previous conversation', () => nav({}, prev.slug), 'K', !!prev)
    add('Navigation', 'Keyboard shortcuts', () => palette.show(true), '?', true, 'help')
    if (currentSlug) add('Navigation', 'Back to list', () => nav())
    const active = !!r && !writing
    add('Conversation', 'Archive', () => r && write(r, 'archive'), 'E', active && !!r?.in_inbox)
    add('Conversation', 'Mark as read', () => r && write(r, 'read'), 'Shift I', active && !!r?.unread_count)
    add('Conversation', 'Mark as unread', () => r && write(r, 'unread'), 'Shift U', active)
    add('Conversation', 'Undo last Gmail action', undoChange, 'Z', !!notice?.undo && !writing)
    if (r) {
      if (!r.in_inbox)
        add('Conversation', 'Move to Inbox', () => write(r, 'inbox'), undefined, !writing, 'unarchive')
      add('Conversation', 'Rename conversation', () => reader?.rename(), undefined, true, 'title subject')
      add('Conversation', 'Edit private notes', () => reader?.focusNotes())
      for (const [kind, label] of [
        ['Project', 'Change project'],
        ['Track', 'Assign track'],
        ['Tasks', 'Link tasks'],
        ['Priority', 'Set priority'],
        ['Reminder', 'Set reminder'],
      ]) {
        if (kind !== 'Track' || r.project_id) add('Conversation', label, () => showOptions(kind, r))
      }
      add('Conversation', r.reply_later_since ? 'Clear reply later' : 'Reply later', () =>
        save(r, { reply_later: !r.reply_later_since }),
      )
      add('Conversation', r.waiting_since ? 'Stop waiting' : 'Mark as waiting', () =>
        save(r, { waiting: !r.waiting_since }),
      )
      add('Conversation', 'Open in Gmail', () => window.open(r.gmail_url, '_blank', 'noopener,noreferrer'))
    }
    for (const v of views) {
      if (v === 'Inbox' || data?.tabs[v])
        add('Views', v === 'All mail' ? 'Workspace' : v, () => nav({ view: v }), undefined, true, v)
    }
    add('Views', 'Filters', () => showOptions('Filters'))
    add('Views', data?.settings.split ? 'Switch to list view' : 'Switch to split view', () =>
      layout(!data?.settings.split),
    )
    add('Workspace', 'Settings', () => goto('/settings'))
    add('Workspace', 'Refresh Gmail', () => api('sync', {}), undefined, !!status?.accounts.length, 'sync')
    add('Projects', 'All projects', () => nav({ project: '', track: '', task: '' }))
    for (const group of projectGroups([unsorted, ...(data?.projects ?? [])])) {
      const label = group.name === 'Projects' ? group.name : group.name + ' projects'
      for (const p of group.items) add(label, p.name, () => nav({ project: p.id, track: '', task: '' }))
    }
    const names = new Map(data?.projects.map((p) => [p.id, p.name]))
    const project = (id: string) => names.get(id) ?? 'Unsorted'
    for (const t of data?.tracks ?? [])
      add('Tracks', t.name + ' · ' + project(t.project_id), () =>
        nav({ project: t.project_id, track: t.id, view: 'All mail' }, '', true),
      )
    for (const t of data?.tasks ?? [])
      add(
        'Tasks',
        t.external_id + ' · ' + t.title,
        () => nav({ project: t.project_id, task: t.id, view: 'All mail' }, '', true),
        undefined,
        true,
        project(t.project_id),
      )
    return list
  })
  function keys(e: KeyboardEvent) {
    if (
      document.querySelector('dialog[open]') ||
      e.defaultPrevented ||
      e.isComposing ||
      e.altKey ||
      popup ||
      !palette
    )
      return
    if ((e.metaKey || e.ctrlKey) && !e.shiftKey && e.code === 'KeyK') {
      e.preventDefault()
      if (!e.repeat) void palette.show()
      return
    }
    if (palette.isOpen() || e.ctrlKey || e.metaKey) return
    if ((e.target as HTMLElement).closest('input,textarea,select,[contenteditable]')) {
      if (e.key === 'Escape') (e.target as HTMLElement).blur()
      return
    }
    if (e.key === 'Escape') {
      if (drawer) drawer = false
      else if (currentSlug) nav()
      return
    }
    const key = e.key === '?' ? '?' : e.shiftKey ? 'Shift ' + e.code.replace('Key', '') : e.key.toUpperCase()
    const command = commands.find((c) => c.key === key && c.available)
    if (command) {
      e.preventDefault()
      if (!e.repeat || key === 'J' || key === 'K') command.run()
    }
  }
</script>

<svelte:window onkeydown={keys} />
<svelte:document onvisibilitychange={() => (visible = !document.hidden)} />
<Commands bind:this={palette} {commands} {searchMail} />
<header class="topbar" class:searching>
  <button
    class="sidebarToggle"
    aria-label="Toggle sidebar"
    aria-expanded={small.current ? drawer : !collapsed}
    onclick={() => {
      if (small.current) drawer = !drawer
      else collapsed = !collapsed
    }}
  >
    <Menu />
  </button>
  <div class="brand flex"><img src="/globe.svg" alt="" /><span>o3link</span></div>
  <SourceSwitch project={context.slug} />
  {#if data}
    <div class="breadcrumbs flex">
      <button
        title={opened ? 'Change project' : 'Browse projects'}
        disabled={!!currentSlug && !opened}
        onclick={(e) => open(e, opened ? 'Project' : 'Browse projects', opened)}
      >
        <span>{projectIcon(context)}</span><span class="cut">{context.name}</span>
      </button>
      {#if context.id !== 'unsorted'}
        {#if opened && opened.project_id && !data.tracks.some((t) => t.project_id === opened?.project_id)}
          <button class="addTrack" onclick={(e) => open(e, 'New track', opened)}>
            <Plus /> Add track
          </button>
        {:else}
          <ChevronRight />
          <button
            title={opened ? 'Assign track' : 'Browse tracks'}
            disabled={!!currentSlug && !opened}
            onclick={(e) => open(e, opened ? 'Track' : 'Browse tracks', opened)}
          >
            {#if contextTrack}<span class="trackdot" style={tint(contextTrack)}></span>{/if}
            <span class="cut">{contextTrack?.name || (opened ? 'No track' : 'All tracks')}</span>
          </button>
        {/if}
      {/if}
    </div>
  {/if}
  <div class="right flex headerTools">
    {#if searching}
      <form
        class="search flex"
        onsubmit={(e) => {
          e.preventDefault()
          searchMail(search.trim())
        }}
      >
        <Search /><input
          id="search"
          class="grow"
          type="search"
          placeholder="Search mail, notes and links"
          aria-label="Search mail"
          bind:value={search}
          bind:this={searchBox}
          oninput={(e) => {
            if (!e.currentTarget.value && f.q) clearSearch()
          }}
          onblur={() => {
            searching = false
          }}
        />
      </form>
    {:else}
      <button class="searchTrigger" aria-label="Search mail" onclick={focusSearch}>
        <Search /><span>Search</span><kbd>/</kbd>
      </button>
    {/if}
    <button
      class="paletteTrigger"
      title="Command palette"
      aria-label="Command palette"
      onclick={() => palette.show()}
    >
      <kbd>{modifier}</kbd>
    </button>
    <button title="Keyboard shortcuts (?)" aria-label="Keyboard shortcuts" onclick={() => palette.show(true)}>
      <CircleHelp />
    </button>
    {#if status?.due}<button id="attention" onclick={() => nav({ view: 'Reminders' }, '', true)}>
        <Bell />{status.due} due
      </button>{/if}
    {#if status?.accounts.length}<button title="Refresh Gmail" onclick={() => api('sync', {})}>
        <RefreshCw class={status.accounts.some((a) => a.syncing) ? 'spin' : ''} />
      </button>{/if}
    <a class="flex" href="/settings" aria-label="Settings" title="Settings">
      <Settings />
    </a>
    {#if account}<a href="/settings" class="profile" title={account.email} aria-label={account.email}>
        <span class="avatar me">
          {account.email[0].toUpperCase()}
          {#if account.photo_id}<img
              alt=""
              src={'/api/photos/' + account.photo_id}
              onerror={(e) => e.currentTarget.setAttribute('hidden', '')}
            />{/if}
        </span>
      </a>{/if}
  </div>
</header>
<main>
  {#if data}
    {#if drawer}<button class="shade" aria-label="Close sidebar" onclick={() => (drawer = false)}
      ></button>{/if}
    {#if small.current ? drawer : !collapsed}
      <aside class="navigation" class:drawer>
        <ProjectRows
          reordered={refresh}
          {projects}
          current={f.project || ''}
          counts={data.sidebar}
          mail
          unread={data.unread_projects}
          {changeIcon}
          select={(id) => nav({ project: id, track: '', task: '' })}
          created={async (p) => {
            await refresh()
            nav({ project: p.id, track: '', task: '' })
          }}
        />
        {#if f.project !== 'unsorted'}
          <div class="flex cap trackHeading">
            Tracks
            {#if f.project}<button class="right" title="New track" onclick={(e) => open(e, 'New track')}>
                <Plus />
              </button>{/if}
          </div>
          <button class="allTracks" class:active={!f.track} onclick={() => nav({ track: '' })}>
            <LayoutGrid />All tracks
          </button>
          {#each data.tracks.filter((t) => !f.project || t.project_id === f.project) as t}
            {@const pending = f.project ? data.unread_tracks[t.id] : 0}
            {@const hint = inboxHint(pending)}
            <div class="sideRow" class:active={f.track === t.id}>
              <button
                class="trackLink"
                aria-label={pending ? t.name + ', ' + hint : undefined}
                title={pending
                  ? undefined
                  : projects.find((p) => p.id === t.project_id)?.name + ' · ' + t.name}
                onclick={() => nav({ track: f.track === t.id ? '' : t.id })}
              >
                <span class="trackdot" style={tint(t)}></span><span class="cut">{t.name}</span>
                {#if pending}<SidebarCount {hint} />{/if}
              </button>
              <button
                class="editTrack"
                title="Edit track"
                onclick={(e) => open(e, 'Edit track', undefined, t)}
              >
                <Ellipsis />
              </button>
            </div>
          {/each}
        {/if}
        {#if drawer}
          <div class="drawerActions flex">
            <button
              title="Keyboard shortcuts"
              onclick={() => {
                drawer = false
                palette.show(true)
              }}
            >
              <CircleHelp />
            </button>
            {#if status?.accounts.length}<button title="Refresh Gmail" onclick={() => api('sync', {})}>
                <RefreshCw />
              </button>{/if}
            <a href="/settings"><Settings />Settings</a>
          </div>
        {/if}
        <div class="foot">
          {#each status?.accounts ?? [] as a}<small title={a.email} class:warn={a.error}>
              {a.error ||
                (a.syncing
                  ? 'Syncing…'
                  : a.last_sync_at
                    ? 'Synced ' + date(a.last_sync_at) + ' · ' + time(a.last_sync_at)
                    : 'Preparing inbox…')}
            </small>{/each}
        </div>
      </aside>
      {#if !small.current}<SidebarResize />{/if}
    {/if}
    <section id="middle">
      <div class="filters">
        <div class="listBar">
          <div class="tabs flex">
            {#each views as v}
              {@const count = data.tabs[v] || 0}
              {#if v === view || (count && (v !== 'All mail' || count !== data.tabs.Inbox))}<button
                  class:on={v === view}
                  onclick={() => nav({ view: v })}
                >
                  {v === 'All mail'
                    ? f.q
                      ? 'Search results'
                      : 'Workspace'
                    : v}{#if count || (v === 'All mail' && f.q)}<small>
                      {v === 'All mail' && f.q && view === v
                        ? total + (mailbox && total ? suffix : '')
                        : count}
                    </small>{/if}
                </button>{/if}
            {/each}
          </div>
          <div class="facets">
            <button
              title={data.settings.split ? 'Switch to list' : 'Switch to split view'}
              onclick={() => layout(!data?.settings.split)}
            >
              {#if data.settings.split}<List />{:else}<Columns2 />{/if}
            </button>
            <button title="Reverse sort" onclick={() => nav({ sort: f.sort ? '' : 'reverse' })}>
              {#if f.sort}<ArrowUp />{:else}<ArrowDown />{/if}
            </button>
            <button title="Tasks" class:set={!!f.task} onclick={(e) => open(e, 'Tasks')}>
              <Search /><span class="cut">
                {data.tasks.find((t) => t.id === f.task)?.external_id || 'Tasks'}
              </span>
            </button>
            <button title="Filters" onclick={(e) => open(e, 'Filters')}>
              <SlidersHorizontal /><span>Filters</span>
            </button>
          </div>
        </div>
        <div class="applied">
          {#each flags as flag}<button
              onclick={() => nav({ flags: flags.filter((x) => x !== flag).join(',') })}
            >
              {flag}<X />
            </button>{/each}{#if f.priority}<button onclick={() => nav({ priority: '' })}>
              {levels[+f.priority]}<X />
            </button>{/if}{#if f.q}<button onclick={clearSearch}>{f.q}<X /></button>{/if}
        </div>
      </div>
      <div id="list" class:global={!f.project} class:reminders={view === 'Reminders'} bind:this={list}>
        {#if mailbox && loadedQuery === query}
          <div class="flex group searchProgress">
            <span aria-live="polite">
              {#if total}{total}{suffix} {total === 1 && !suffix ? 'result' : 'results'}
              {:else if Object.values(busy).includes('Searching…') || classifying}Searching
              {:else}No results{incomplete ? ' yet' : ''}{/if}
              in {scopeName}
            </span>
            {#if f.track && searchProject && (matches.sameProject || incomplete || classifying)}
              <button onclick={() => nav({ project: searchProject, track: '' })}>
                {matches.sameProject ? matches.sameProject + suffix + ' more in' : 'Search all of'}
                {projectName}
              </button>
            {/if}
            {#if (searchProject || f.track) && (matches.elsewhere || incomplete || classifying)}
              <button onclick={() => nav({ project: '', track: '' })}>
                {matches.elsewhere && !classifying
                  ? matches.elsewhere + suffix + ' elsewhere'
                  : 'Search everywhere'}
              </button>
            {/if}
            {#if classifying}<small>Matching projects…</small>{/if}
            {#each status?.accounts ?? [] as a}{#if tokens[a.id] !== 'done'}<button
                  class="outline"
                  disabled={busy[a.id] === 'Searching…'}
                  onclick={() => more(a.id, !!busy[a.id] && !tokens[a.id])}
                >
                  {busy[a.id] ||
                    (tokens[a.id] ? 'More results' : 'Search Gmail')}{#if (status?.accounts.length ?? 0) > 1}
                    · {a.email}{/if}
                </button>{/if}{/each}
          </div>{/if}
        {#each items as r (r.id)}
          {@const p = data.projects.find((p) => p.id === r.project_id) ?? unsorted}

          {@const badges = conversationLabels(r, data.mail_labels[r.account_id])
            .filter((l) => l.id !== 'SNOOZED' && !(l.id === 'INBOX' && view === 'Inbox'))
            .sort((a, b) => Number(b.custom) - Number(a.custom))}
          {@const track = data.tracks.find((t) => t.id === r.track_id)}
          {@const tasks = data.tasks.filter((t) => r.task_ids.includes(t.id) && t.id !== f.task)}
          {@const icon = !r.priority && r.sender_icon}
          <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
          <div
            class="rowwrap scan"
            class:sel={r.slug === currentSlug}
            class:unread={r.unread_count > 0}
            class:menuOpen={popup?.r?.id === r.id}
            onclick={(e) => {
              if (!(e.target as HTMLElement).closest('button')) nav({}, r.slug)
            }}
            oncontextmenu={(e) => open(e, 'Actions', r)}
          >
            {#if !f.project}<button class="projbtn" title={p.name} onclick={(e) => open(e, 'Project', r)}>
                <span>{projectIcon(p)}</span><span>{p.name}</span>
              </button>{/if}
            <button
              class={'pr pr' + (r.priority || 0)}
              title={levels[r.priority || 0]}
              onclick={(e) => open(e, 'Priority', r)}
            >
              {#if icon}
                {#key icon}
                  <img
                    src={icon}
                    class:contact={icon.startsWith('/api/photos/')}
                    width="17"
                    height="17"
                    alt=""
                    loading="lazy"
                    onerror={(event) => event.currentTarget.setAttribute('hidden', '')}
                  />
                {/key}
              {/if}
              <Flag fill={r.priority ? 'currentColor' : 'none'} />
            </button>
            <SenderNames row={r} />
            <button class="subject cut" dir="auto" title={r.title} onclick={() => nav({}, r.slug)}>
              {r.personal_title || r.title.replace(/^(?:(?:re|fw|fwd):\s*)+/i, '') || r.title}
            </button>
            <div class="details">
              <div class="work">
                {#if track && track.id !== f.track}<button
                    class="trackBadge"
                    style={tint(track)}
                    onclick={() => nav({ track: track.id })}
                  >
                    {track.name}
                  </button>{/if}{#each tasks.slice(0, 2) as t}<button
                    class="taskref"
                    title={t.title}
                    onclick={() => nav({ task: t.id })}
                  >
                    {t.external_id}
                  </button>{/each}{#if tasks.length > 2}<button onclick={(e) => open(e, 'Tasks', r)}>
                    +{tasks.length - 2}
                  </button>{/if}
              </div>
              <div class="signals">
                {#if r.reminder}{@const due = r.reminder.due_at}<button
                    class="signal pending"
                    class:late={due <= now}
                    title={r.reminder.purpose + ' · ' + new Date(due).toLocaleString()}
                    onclick={(e) => open(e, 'Reminder', r)}
                  >
                    <Bell /><span>{date(due)} {time(due)}</span>
                  </button>{/if}
                {#if r.waiting_since}<span class="signal" class:merged={r.response_received} title="Waiting">
                    <Hourglass /><span>{r.response_received ? 'Replied' : 'Waiting'}</span>
                  </span>{/if}
                {#if r.reply_later_since}<span class="signal" title="Reply later">
                    <Clock3 /><span>Reply later</span>
                  </span>{/if}
                {#if r.snoozed}<span class="signal sleep" title="Snoozed">
                    <Moon /><span>Snoozed</span>
                  </span>{/if}
              </div>
              {#if badges.length}
                <div class="listLabels" title={badges.map((l) => l.name).join(' · ')}>
                  {#each badges.slice(0, 2) as badge}
                    <bdi
                      class="mailBadge cut"
                      class:custom={badge.custom}
                      class:important={badge.id === 'IMPORTANT'}
                    >
                      {badge.name}
                    </bdi>
                  {/each}
                  {#if badges.length > 2}<small>+{badges.length - 2}</small>{/if}
                </div>
              {/if}
            </div>
            <div class="marker">
              {#if r.kind === 'calendar'}
                {#if !r.google_calendar || !icon}<CalendarDays />{/if}
              {:else if r.has_attachments}<Paperclip />{/if}
            </div>
            <div class="rowDate">
              <time>{date(r.last_message_at)}</time><button
                class="rowMore"
                aria-label="Conversation actions"
                onclick={(e) => open(e, 'Actions', r)}
              >
                <Ellipsis />
              </button>
            </div>
          </div>
        {:else}
          {#if loadedQuery === query && status && !status.accounts.length}<div class="empty">
              <h2>Connect your Gmail inbox</h2>
              <p>Your projects are ready. Connect a mailbox to start organizing conversations on this Mac.</p>
              <a class="primary" href="/settings">Set up Gmail →</a>
            </div>
          {:else if loadedQuery === query && !mailbox}<div class="empty">
              {Object.values(busy).includes('Searching…')
                ? 'Searching Gmail…'
                : status?.accounts.some((a) => a.syncing)
                  ? 'Syncing mail…'
                  : 'No conversations in this view.'}{#if query}<button onclick={() => nav({}, '', true)}>
                  Back to inbox
                </button>{/if}
            </div>{/if}
        {/each}
        {#if hasMore}
          {#key items.length}<div class="pageSentinel" bind:this={sentinel}></div>{/key}
        {/if}
      </div>
    </section>
    <article>
      {#if detail && currentSlug === detail.row.slug}
        {#key currentSlug}<Reader
            bind:this={reader}
            {write}
            {writing}
            {current}
            {total}
            {detail}
            {data}
            {open}
            {save}
            {now}
            {view}
            back={() => nav()}
            prev={previousRow ? () => nav({}, previousRow.slug) : undefined}
            next={(removed || current >= 0) && (nextRow || hasMore) ? advance : undefined}
            refresh={() => refresh()}
          />{/key}
      {:else}<div class="empty">
          {readerError ||
            (currentSlug ? 'Opening conversation…' : 'Select a conversation')}{#if currentSlug}<button
              onclick={() => nav()}
            >
              Back to list
            </button>{/if}
        </div>{/if}
    </article>
    {#if popup}{#key popup}<Popup
          message={popup.mid ? detail?.messages.find((m) => m.id === popup?.mid) : undefined}
          displayActions={popup.kind === 'Message' && popup.mid
            ? reader?.displayActions(popup.mid)
            : undefined}
          {write}
          {writing}
          {popup}
          {data}
          {f}
          {save}
          close={() => (popup = undefined)}
          filter={nav}
          refresh={() => refresh()}
        />{/key}{/if}
  {/if}
  {#if error}<div class="warn">{error}</div>{/if}
</main>

{#if progress || pageError}
  <div class="pageProgress" role="status">
    {#if pageError}Couldn’t load more conversations. <button onclick={() => loadMore()}>Retry</button>
    {:else}<span class="spinner"></span>{progress}{/if}
  </div>
{/if}
{#if notice}<div class="actionToast" role="status">
    {notice.text}
    {#if notice.settings}<a href="/settings">Settings</a>{/if}
    {#if notice.undo}<button onclick={undoChange} title="Undo (Z)">Undo</button>{/if}
    <button title="Dismiss" onclick={() => (notice = undefined)}><X /></button>
  </div>{/if}

<style>
  .pageSentinel {
    height: 1px;
  }
  .pageProgress {
    position: fixed;
    bottom: 20px;
    left: 50%;
    transform: translateX(-50%);
    z-index: 20;
    display: flex;
    align-items: center;
    gap: 9px;
    padding: 9px 14px;
    border-radius: 18px;
    border: 1px solid var(--line);
    background: white;
    color: var(--green);
    box-shadow: 0 2px 9px #172c2220;
    font-size: 13px;
    width: max-content;
    max-width: 95vw;
  }
  .pageProgress button {
    font-weight: 600;
  }
  .spinner {
    width: 14px;
    height: 14px;
    border-radius: 50%;
    border: 2px solid #cde5dd;
    border-top-color: var(--green);
    animation: spin 0.8s linear infinite;
  }
  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .spinner {
      animation: none;
    }
  }
  .listLabels {
    margin-left: auto;
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: 4px;
    max-width: clamp(110px, 15cqw, 210px);
    min-width: 0;
  }
  .listLabels .mailBadge {
    min-width: 0;
    line-height: 16px;
    padding: 3px 6px;
  }
  .listLabels small {
    flex: none;
    font-size: 12px;
  }
  @container inbox (min-width:681px) {
    #list .scan .details:has(.listLabels) .signals {
      margin-left: auto;
      flex-grow: 0;
    }
    .signals:has(.signal) + .listLabels {
      margin-left: 0;
    }
    #list .details:has(.work:not(:empty)) .listLabels {
      max-width: 45%;
    }
  }
  @container inbox (max-width:680px) {
    #list .scan .listLabels {
      grid-column: 1/-1;
      grid-row: 3;
      max-width: 100%;
      padding-top: 2px;
    }
    #list:not(.reminders) .scan .details:has(.signal):has(.listLabels) .work:not(:empty) {
      grid-column: 1/-4;
      justify-content: flex-start;
    }
    #list:not(.reminders) .scan .details:has(.signal) .work:not(:empty) ~ .listLabels {
      grid-column: -4/-1;
      max-width: min(40cqw, 138px);
    }
    #list.reminders .scan .listLabels {
      grid-row: 5;
    }
    #list .scan .details .signals:not(:has(.signal)) + .listLabels {
      grid-column: -4;
      grid-row: 1;
      max-width: min(26cqw, 130px);
      padding-top: 0;
    }
    .listLabels .mailBadge {
      font-size: 11px;
      padding: 1px 5px;
    }
  }

  .headerTools {
    gap: 3px;
  }
  .paletteTrigger {
    padding: 4px;
  }
  .paletteTrigger kbd {
    font-size: 13px;
    color: #53635e;
  }
  @media (max-width: 760px) {
    .headerTools {
      gap: 0;
    }
    .headerTools button,
    .headerTools a {
      padding: 5px;
    }
    .paletteTrigger {
      display: none;
    }
  }
</style>
