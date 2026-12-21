<script lang="ts">
  import { onMount } from 'svelte'
  import { MediaQuery } from 'svelte/reactivity'
  import { page } from '$app/state'
  import { goto } from '$app/navigation'
  import {
    Archive,
    BellOff,
    Pin,
    Menu,
    Search,
    Settings,
    RefreshCw,
    Users,
    NotebookPen,
    Star,
    X,
  } from '@lucide/svelte'
  import SourceSwitch from '../../../lib/SourceSwitch.svelte'
  import SidebarResize from '../../../lib/SidebarResize.svelte'
  import ProjectRows from '../../../lib/ProjectRows.svelte'
  import { api, type Project } from '../../../lib/api'
  import ProjectPopup from '../ProjectPopup.svelte'
  let picker = $state<ProjectPopup>()
  import { projectIcon } from '../../../lib/projectIcons'
  import { path, title, when, preview, type Index, type Message, type Page, type Chat } from '../data'
  import Conversation from '../Conversation.svelte'
  const small = new MediaQuery('(max-width: 980px)')
  const phone = new MediaQuery('(max-width: 750px)')
  let drawer = $state(false),
    collapsed = $state(false),
    data = $state<Index>(),
    error = $state(''),
    refreshing = $state(false)
  let which = $state('All chats'),
    query = $state(''),
    input: HTMLInputElement,
    hits = $state<Message[]>([]),
    busy = $state(false),
    more = $state(''),
    limit = $state(80),
    searchError = $state('')
  let serial = 0,
    version = 0
  const projects = $derived([
    { name: 'All projects', icon: data?.icons.all_icon || '📥', id: '', slug: 'all' },
    { name: 'Unsorted', icon: data?.icons.unsorted_icon || '➕', id: 'unsorted', slug: 'unsorted' },
    ...(data?.projects || []),
  ])
  const nav = $derived(page.state as { waProject?: string; waMessage?: string })
  const current = $derived(
    data?.items.find(
      (c) => c.slug === page.params.chat || c.broadcasts?.some((b) => b.slug === page.params.chat),
    ),
  )
  const selected = $derived(current?.jid || '')
  const around = $derived(nav.waMessage || '')
  const project = $derived(
    projects.find((p) => p.id === nav.waProject) ||
      projects.find((p) => p.slug === page.url.searchParams.get('project')) ||
      projects.find((p) => p.id === current?.project_id) ||
      projects[0],
  )
  const projectCounts = $derived.by(() => {
    const counts: Record<string, number> = { all: 0 }
    const unread: Record<string, { total: number; muted: number }> = {}
    for (const chat of data?.items || []) {
      if (chat.archived) continue
      counts.all++
      const id = chat.project_id || 'unsorted'
      counts[id] = (counts[id] ?? 0) + 1
      if (!chat.project_id || !chat.unread) continue
      const activity = (unread[id] ??= { total: 0, muted: 0 })
      activity.total++
      if (chat.muted) activity.muted++
    }
    return { counts, unread }
  })
  const scope = $derived(
    (data?.items || []).filter((x) => !project.id || (x.project_id || 'unsorted') === project.id),
  )
  const byId = $derived.by(() => {
    const map = new Map(scope.map((x) => [x.jid, x]))
    for (const chat of scope) for (const source of chat.broadcasts ?? []) map.set(source.jid, chat)
    return map
  })

  const q = $derived(query.trim().toLowerCase())
  const active = $derived(scope.filter((c) => !c.archived))
  const archived = $derived(scope.filter((c) => c.archived))
  const archivedUnread = $derived(archived.filter((c) => c.unread).length)
  const filtered = $derived(
    (q ? scope : which === 'Archived' ? archived : active).filter(
      (c) =>
        (which !== 'Unread' || c.unread) &&
        (!q || [c.title, c.name, c.profile, c.notes, c.jid].join(' ').toLowerCase().includes(q)),
    ),
  )
  const results = $derived(hits.filter((m) => byId.has(m.chat)))
  const saved = $derived(data?.stars.filter((s) => byId.has(s.chat)) || [])
  const tabs = $derived([
    ['All chats', active.length],
    ['Unread', active.filter((x) => x.unread).length],
    ['Starred', saved.length],
  ] as const)
  let retryDesktop = false
  function retry() {
    retryDesktop = true
    void refresh()
  }
  let again = false
  async function refresh() {
    if (refreshing) {
      again = true
      return
    }
    refreshing = true
    const stamp = version
    try {
      const params = new URLSearchParams()
      if (data?.checkpoint) params.set('since', data.checkpoint)
      if (retryDesktop) params.set('retry_desktop', 'true')
      const next = await api<Index>('whatsapp/chats?' + params)
      next.items.sort((a, b) => Number(b.pinned) - Number(a.pinned))
      retryDesktop = false
      if (stamp !== version) return
      if (data && data.store !== next.store) {
        query = ''
        which = 'All chats'
        hits = []
      }
      const initial = !data
      data = next
      error = ''
      if (initial && current?.archived && !around) which = 'Archived'
      if (initial && !page.params.chat && !phone.current && active.length)
        navigate(active[0], project.id, '', true)
    } catch (e) {
      error = (e as Error).message
    } finally {
      refreshing = false
      if (again) {
        again = false
        void refresh()
      }
    }
  }
  function changed() {
    version++
  }
  const chatUrl = (c: Chat) => '/whatsapp/' + c.slug
  function navigate(c: Chat | undefined, projectId = project.id, mid = '', replace = false) {
    const slug = projects.find((p) => p.id === projectId)?.slug
    const url = c
      ? chatUrl(c)
      : '/whatsapp' + (projectId && slug ? '?project=' + encodeURIComponent(slug) : '')
    void goto(url, {
      state: { waProject: projectId, waMessage: mid },
      replace,
      reset: false,
      persistState: true,
    })
  }
  function back() {
    navigate(undefined)
  }
  function pick(id: string, keep = '') {
    drawer = false
    limit = 80
    query = ''
    which = keep && current?.archived ? 'Archived' : 'All chats'
    const chat = keep
      ? current
      : phone.current
        ? undefined
        : data?.items.find((c) => !c.archived && (!id || (c.project_id || 'unsorted') === id))
    navigate(chat, id)
  }
  async function icon(id: string, icon: string) {
    if (!id || id === 'unsorted') await api('settings', { [id ? 'unsorted_icon' : 'all_icon']: icon })
    else await api('projects', { id, icon })
    changed()
    if (data) {
      if (!id || id === 'unsorted') data.icons[id ? 'unsorted_icon' : 'all_icon'] = icon
      else data.projects.find((x) => x.id === id)!.icon = icon
    }
  }
  async function created(p: Project) {
    changed()
    data?.projects.push(p)
    pick(p.id)
  }
  function open(jid: string, mid = '') {
    const chat = byId.get(jid)
    if (chat) navigate(chat, project.id, mid)
  }
  function tab(t: string) {
    which = t
    query = ''
    limit = 80
    const star = t === 'Starred' ? saved[0] : undefined
    navigate(
      phone.current ? undefined : t === 'Starred' ? byId.get(star?.chat || '') : filtered[0],
      project.id,
      phone.current ? '' : star?.id,
    )
  }
  async function search(token: number, cursor = '') {
    if (!data || (busy && cursor)) return
    busy = true
    searchError = ''
    try {
      let items: Message[],
        next = ''
      if (query.trim()) {
        const r = await api<Page>(path('messages', data.store, { q: query.trim(), cursor }))
        items = r.items
        next = r.cursor
      } else {
        const offset = Number(cursor || 0)
        items = await api<Message[]>(path('starred', data.store, { offset: String(offset) }))
        if (offset + 25 < data.stars.length) next = String(offset + 25)
      }
      if (token === serial) {
        hits = cursor ? [...hits, ...items] : items
        more = next
      }
    } catch (e) {
      if (token === serial) searchError = (e as Error).message
    } finally {
      if (token === serial) busy = false
    }
  }
  const archive = $derived(data?.store)
  const starKey = $derived(which === 'Starred' ? JSON.stringify(data?.stars) : '')
  $effect(() => {
    const token = ++serial,
      term = q,
      store = archive,
      starIDs = starKey
    hits = []
    more = ''
    busy = false
    searchError = ''
    limit = 80
    if (!store || (!term && !starIDs)) return
    busy = true
    const timer = setTimeout(() => void search(token), term ? 280 : 0)
    return () => clearTimeout(timer)
  })
  onMount(() => {
    void refresh()
    const poll = () => {
      if (!document.hidden) void refresh()
    }
    const id = setInterval(poll, 15000)
    document.addEventListener('visibilitychange', poll)
    return () => {
      clearInterval(id)
      document.removeEventListener('visibilitychange', poll)
    }
  })
  function keys(e: KeyboardEvent) {
    if (document.querySelector('.popup:popover-open')) return
    if (e.target instanceof HTMLElement && e.target.closest('input,textarea,dialog,select')) return
    if (e.key === '/') {
      e.preventDefault()
      if (phone.current && current) back()
      input.focus()
    }
    if (e.key === 'Escape') {
      if (drawer) drawer = false
      else if (query) query = ''
      else if (phone.current && current) back()
    }
  }
</script>

<svelte:window onkeydown={keys} />
<header class="topbar">
  <button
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
  <SourceSwitch whatsapp project={project.slug} />
  <div class="breadcrumbs flex">
    <button
      title="Browse projects"
      aria-haspopup="dialog"
      disabled={!data}
      onclick={(e) => picker?.show(e.currentTarget)}
    >
      <span>{projectIcon(project)}</span><span class="cut">{project.name}</span>
    </button>
  </div>
  <div class="headerTools flex right">
    <button title="Refresh WhatsApp" disabled={refreshing} onclick={retry}><RefreshCw /></button>
    <a href="/settings#whatsapp" title="Settings"><Settings /></a>
  </div>
</header>
<main>
  {#if small.current && drawer}<button
      class="shade"
      aria-label="Close sidebar"
      onclick={() => (drawer = false)}
    ></button>{/if}
  {#if small.current ? drawer : !collapsed}
    <aside class="navigation" class:drawer={small.current}>
      <ProjectRows
        reordered={refresh}
        {projects}
        current={project.id}
        {...projectCounts}
        select={pick}
        changeIcon={icon}
        {created}
      />
      <div class="foot">{data?.connected ? 'WhatsApp connected' : data ? 'Offline · Local history' : ''}</div>
    </aside>
    {#if !small.current}<SidebarResize />{/if}
  {/if}
  <section class="chatlist" class:hidden={phone.current && !!data && !!page.params.chat}>
    <div class="waTabs">
      {#each tabs as [t, n]}<button class:on={which === t} onclick={() => tab(t)}>
          {t} <small>{n}</small>
        </button>{/each}
    </div>
    <div class="find flex">
      <Search /><input
        class="grow"
        type="search"
        aria-label="Search chats and messages"
        placeholder="Search chats and messages"
        bind:this={input}
        bind:value={query}
        oninput={() => (which = 'All chats')}
        onkeydown={(e) => {
          if (e.key === 'Escape') query = ''
        }}
      />{#if query}<button aria-label="Clear search" onclick={() => (query = '')}><X /></button>{/if}
    </div>
    {#if !q && (which === 'All chats' || which === 'Archived') && (archived.length || which === 'Archived')}
      <button
        class="archiveRow"
        class:chosen={which === 'Archived'}
        aria-pressed={which === 'Archived'}
        onclick={() => tab(which === 'Archived' ? 'All chats' : 'Archived')}
      >
        <Archive /> Archived
        {#if archivedUnread}<span class="right" title={archivedUnread + ' unread chats'}>
            {archivedUnread}
          </span>{/if}
      </button>
    {/if}
    {#if error}<p role="alert">
        {error} <button onclick={refresh}>Retry</button>
      </p>{:else if data && !data.connected}<p>Sync offline · Showing local history</p>{/if}
    {#if data?.desktop_unavailable}
      <p role="status">
        Desktop names and media unavailable. <a href="/settings#whatsapp">Check o3chat access</a>
        <button disabled={refreshing} onclick={retry}>Retry</button>
      </p>
    {/if}
    {#key project.id + which + q}
      <div
        class="rows grow"
        onscroll={(e) => {
          const el = e.currentTarget
          if (el.scrollTop + el.clientHeight > el.scrollHeight - 300) limit += 50
        }}
      >
        {#if !data && !error}<p>Loading chats…</p>{/if}
        {#if which !== 'Starred'}
          {#each filtered.slice(0, limit) as c (c.jid)}
            <a
              class="chat"
              href={chatUrl(c)}
              class:hasUnread={!!c.unread}
              class:active={selected === c.jid && !around}
              aria-current={selected === c.jid && !around ? 'page' : undefined}
              onclick={(e) => {
                if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return
                e.preventDefault()
                open(c.jid)
              }}
            >
              <span class="face" style:--h={(c.jid.charCodeAt(4) * 39 + c.jid.charCodeAt(6) * 13) % 360}>
                {#if c.group}<Users />{:else}{Array.from(title(c))[0]}{/if}
                {#if c.avatar && data}
                  {#key c.avatar}
                    <img
                      src={'/api/' + path('avatar/' + c.avatar, data.store)}
                      alt=""
                      loading="lazy"
                      onerror={(e) => e.currentTarget.setAttribute('hidden', '')}
                    />
                  {/key}
                {/if}
              </span>
              <span class="grow">
                <span class="flex">
                  <b class="grow cut" dir="auto">{title(c)}</b>{#if q && c.archived}<span
                      class="archivedLabel"
                    >
                      Archived
                    </span>{/if}
                  {#if c.pinned}<span class="indicator" title="Pinned"><Pin aria-label="Pinned" /></span>{/if}
                  {#if c.muted}<span class="indicator" title="Muted">
                      <BellOff aria-label="Muted" />
                    </span>{/if}
                  <small>{when(c.at)}</small>
                </span>
                {#if c.profile && c.profile !== title(c)}
                  <span class="profile cut" title="WhatsApp profile name">~<bdi>{c.profile}</bdi></span>
                {/if}
                <span class="flex sub">
                  <span class="grow cut" dir="auto">{c.preview || c.name}</span>{#if c.unread}<span
                      class="unread"
                      title={c.unread + ' unread'}
                    >
                      {c.unread}
                    </span>{/if}
                </span>
                {#if c.notes}<span class="flex status">
                    <NotebookPen /><span class="cut" dir="auto">{c.notes.split('\n')[0]}</span>
                  </span>{/if}
              </span>
            </a>
          {/each}
          {#if filtered.length > limit}<button class="more" onclick={() => (limit += 50)}>
              More chats
            </button>{/if}
        {/if}
        {#if q || which === 'Starred'}
          {#if q}<p>Messages in {project.name}</p>{/if}
          {#each results as m}
            <button
              class="chat"
              class:hasUnread={!!byId.get(m.chat)?.unread}
              class:active={around === m.id && selected === byId.get(m.chat)?.jid}
              onclick={() => open(m.chat, m.id)}
            >
              {#if !q}<Star color="#bb8726" />{/if}
              <span class="grow">
                <span class="flex">
                  <b class="cut grow">{title(byId.get(m.chat)!)}</b>{#if byId.get(m.chat)?.archived}<span
                      class="archivedLabel"
                    >
                      Archived
                    </span>{/if}<small>{when(m.at)}</small>
                </span><span class="excerpt" dir="auto">{preview(m)}</span>
              </span>
            </button>
          {/each}
          {#if busy}<p>Loading messages…</p>{:else if searchError}<p>
              {searchError} <button onclick={() => search(serial, more)}>Retry</button>
            </p>
          {:else if more}<button class="more" onclick={() => search(serial, more)}>Load more results</button>
          {:else if !results.length}<p>{q ? 'No matching messages' : 'No starred messages here yet.'}</p>{/if}
        {:else if data && !filtered.length}<p>
            {which === 'Unread'
              ? 'All caught up'
              : which === 'Archived'
                ? 'No archived chats'
                : 'No active chats in this project yet.'}
          </p>{/if}
      </div>
    {/key}
    {#if project.id}<button class="more" onclick={() => pick('')}>Browse all chats</button>{/if}
  </section>
  {#if data && page.params.chat && !current}
    <div class="blank grow">
      Chat unavailable in this archive. <button onclick={() => pick('')}>Browse all chats</button>
    </div>
  {:else if data && current}
    {#key data.store + current.jid + around}
      <Conversation
        {data}
        chat={current}
        {around}
        {changed}
        {refresh}
        {back}
        jump={open}
        moved={(id) => {
          if (project.id) pick(id, selected)
        }}
      />
    {/key}
  {:else if !phone.current}<div class="blank grow">Select a chat to read messages</div>{/if}
</main>
{#if data}<ProjectPopup bind:this={picker} {data} browse current={project.id} choose={pick} />{/if}

<style>
  .chatlist {
    display: flex;
    flex-direction: column;
    min-width: 0;
    width: clamp(313px, 25vw, 390px);
    flex: none;
    border-right: 1px solid var(--line);
  }
  .hidden {
    display: none;
  }
  .rows {
    overflow: auto;
  }
  .waTabs {
    display: flex;
    gap: 10px;
    min-height: 54px;
    border-bottom: 1px solid var(--line);
    padding: 0 12px;
    overflow: auto;
    scrollbar-width: none;
  }
  .waTabs button {
    padding: 0 2px;
    gap: 4px;
    white-space: nowrap;
    color: var(--mut);
    border-radius: 0;
    border-bottom: 2px solid transparent;
    font-size: 13px;
  }
  .waTabs small {
    background: #edf2f0;
    padding: 2px 4px;
    border-radius: 5px;
    font-size: 11px;
  }
  .waTabs .on {
    color: var(--green);
    font-weight: 650;
    border-color: var(--green);
  }
  .on small {
    background: #deeee9;
  }
  .archiveRow {
    justify-content: flex-start;
    padding: 11px 19px;
    gap: 12px;
    color: #52645e;
    font-size: 14px;
    border-bottom: 1px solid var(--line);
    border-radius: 0;
  }
  .archiveRow.chosen {
    color: var(--green);
    font-weight: 650;
    background: #e5f2ed;
  }
  .archiveRow span,
  .archivedLabel {
    color: #596862;
    background: #edf1ef;
    font-size: 12px;
    border-radius: 5px;
    padding: 2px 6px;
  }
  .find {
    margin: 10px 13px;
    background: #f3f6f5;
    padding: 0 10px;
    border-radius: 8px;
    color: var(--mut);
    height: 36px;
    flex: none;
  }
  .find input {
    border: 0;
    background: none;
    padding: 0;
    color: #263831;
    outline: none;
  }
  .find:focus-within {
    outline: 1px solid var(--green);
  }
  .find input::-webkit-search-cancel-button {
    display: none;
  }
  .chat {
    display: flex;
    width: 100%;
    padding: 15px 14px;
    align-items: flex-start;
    text-align: left;
    gap: 10px;
    border-radius: 0;
    border-bottom: 1px solid var(--line);
    font-weight: 400;
    background: #eff3f6;
  }
  .chat:hover {
    background: #e6edef;
  }
  .chat.hasUnread {
    background: white;
  }
  .chat.hasUnread:hover {
    background: #f4f8f7;
  }
  .chat.hasUnread b {
    font-weight: 700;
  }
  .chat.hasUnread .sub,
  .chat.hasUnread .excerpt {
    color: #263831;
    font-weight: 500;
  }
  .chat.hasUnread small {
    color: var(--green);
    font-weight: 650;
  }
  .chat.active,
  .chat.active:hover {
    background: #e5f2ed;
  }
  .chat b {
    font-weight: 400;
    font-size: 15px;
  }
  .chat small,
  .chatlist p,
  .foot {
    font-size: 12px;
    color: var(--mut);
  }
  .chatlist p {
    padding: 0 16px;
    line-height: 1.6;
  }
  .face img {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    border-radius: inherit;
    object-fit: cover;
  }
  .face {
    position: relative;
    flex: none;
    border-radius: 50%;
    background: hsl(var(--h) 52% 92%);
    color: hsl(var(--h) 42% 34%);
    font-weight: 650;
    width: 37px;
    height: 37px;
    display: grid;
    place-items: center;
  }
  .profile {
    display: block;
    color: var(--mut);
    font-size: 12px;
    font-weight: 400;
    margin-top: 2px;
  }
  .sub,
  .excerpt {
    color: #566460;
    margin-top: 6px;
  }
  .excerpt {
    display: -webkit-box;
    line-clamp: 3;
    -webkit-line-clamp: 3;
    -webkit-box-orient: vertical;
    overflow: hidden;
    overflow-wrap: anywhere;
  }
  .status {
    font-size: 12px;
    color: #376c5f;
    margin-top: 8px;
    gap: 6px;
  }
  .status :global(svg) {
    width: 14px;
    height: 14px;
  }
  .indicator {
    color: var(--mut);
    display: flex;
    flex: none;
  }
  .indicator :global(svg) {
    width: 13px;
    height: 13px;
  }
  .unread {
    font-size: 11px;
    padding: 2px 6px;
    border-radius: 15px;
    background: var(--green);
    color: white;
  }
  .blank {
    display: grid;
    place-items: center;
    background: #f4f7f6;
    color: var(--mut);
  }
  .more {
    color: var(--green);
    width: 100%;
    padding: 12px;
  }
  @media (max-width: 750px) {
    .chatlist {
      width: 100%;
    }
  }
</style>
