<script lang="ts">
  import { onMount, tick, untrack } from 'svelte'
  import {
    Archive,
    ArchiveRestore,
    ArrowLeft,
    ChevronLeft,
    ChevronRight,
    Mail,
    CheckCheck,
    Download,
    ExternalLink,
    Copy,
    FileText,
    Forward,
    Paperclip,
    PanelRight,
    Pencil,
    Star,
    X,
    Mic,
    ArrowDown,
    ZoomIn,
  } from '@lucide/svelte'
  import { api, elapsed } from '../../lib/api'
  import MessageText from './MessageText.svelte'
  import ProjectPopup from './ProjectPopup.svelte'
  const authorColors = [
    '#116b58',
    '#225cb0',
    '#7345aa',
    '#a13d63',
    '#8b5319',
    '#126b84',
    '#5047b8',
    '#977018',
  ]
  function authorColor(name: string) {
    let hash = 0
    for (const char of name) hash = (Math.imul(hash, 31) + char.charCodeAt(0)) >>> 0
    return authorColors[hash % authorColors.length]
  }
  let picker: ProjectPopup
  import { projectIcon } from '../../lib/projectIcons'
  import PrivateNotes from '../../lib/PrivateNotes.svelte'
  import {
    path,
    title,
    date,
    clock,
    preview,
    queues,
    reactionsFor,
    type Chat,
    type Index,
    type Message,
    type Page,
  } from './data'
  let {
    data,
    chat,
    around,
    changed,
    refresh,
    back,
    jump,
    moved,
  }: {
    data: Index
    chat: Chat
    around: string
    changed: () => void
    refresh: () => Promise<void>
    back: () => void
    jump: (jid: string, mid?: string) => void
    moved: (id: string) => void
  } = $props()
  const store = untrack(() => data.store),
    jid = untrack(() => chat.jid),
    key = 'wa-note-' + store + '-' + jid
  const endpoint = (op: string, params: Record<string, string> = {}) =>
    path(op, store, { chat: jid, ...params })
  const media = (m: Message, view = 'inline') =>
    '/api/' + endpoint('media', { chat: m.chat, mid: m.id, view })
  let notes = $state(untrack(() => sessionStorage.getItem(key) ?? chat.notes)),
    noteStatus = $state(''),
    timer: ReturnType<typeof setTimeout>
  let directMessages = $state<Message[]>([]),
    broadcasts = $state<Message[]>([]),
    cursor = $state(''),
    loading = $state(true),
    older = $state(false),
    error = $state(''),
    problem = $state(''),
    action = $state(false),
    busy = $state(''),
    editing = $state(false),
    rename = $state(''),
    width = $state(0),
    panel = $state<boolean>(),
    lightbox: HTMLDialogElement,
    viewing = $state<Message>(),
    zoom = $state(false),
    box: HTMLDivElement,
    highlight = $state(''),
    below = $state(false)
  let gone = false,
    pending = false,
    last = '',
    flash: ReturnType<typeof setTimeout>
  const wide = $derived(width > 704)
  const showPanel = $derived(panel ?? wide)
  const messages = $derived.by(() => {
    if (!broadcasts.length) return directMessages
    const directIds = new Set(directMessages.map((m) => m.id))
    const oldest = cursor && directMessages.length ? Date.parse(directMessages[0].at) : 0
    return [
      ...directMessages,
      ...broadcasts.filter((m) => !directIds.has(m.id) && (m.id === around || Date.parse(m.at) >= oldest)),
    ].sort((a, b) => Date.parse(a.at) - Date.parse(b.at))
  })
  const viaDesktop = $derived(chat.desktop_read || jid.endsWith('@broadcast'))
  const starred = $derived(
    new Set(
      data.stars
        .filter((s) => s.chat === jid || chat.broadcasts?.some((b) => b.jid === s.chat))
        .map((s) => s.id),
    ),
  )
  const incoming = $derived(messages.findLast((m) => m.eligible))
  const assigned = $derived(data.projects.find((p) => p.id === chat.project_id))
  const reactions = $derived(reactionsFor(messages))
  const idsLoaded = $derived(new Set(messages.map((m) => m.id)))
  let showVersions = $state(false)
  const folded = $derived.by(() => {
    const available = new Set(messages.filter((m) => m.available).map((m) => m.id))
    const referenced = new Set(messages.flatMap((m) => [m.quote_id, m.reaction_to]))
    return new Set(
      messages
        .filter(
          (m) =>
            m.version_of &&
            available.has(m.version_of) &&
            m.id !== around &&
            !starred.has(m.id) &&
            !referenced.has(m.id),
        )
        .map((m) => m.id),
    )
  })
  const visibleMessages = $derived(showVersions ? messages : messages.filter((m) => !folded.has(m.id)))
  const images = $derived(visibleMessages.filter((m) => m.kind === 'image' && m.available))
  const files = $derived(visibleMessages.filter((m) => m.kind && m.kind !== 'image'))
  const chunks = $derived.by(() => {
    const list: Message[][] = []
    for (let m of visibleMessages) {
      if (
        m.reaction_to &&
        (idsLoaded.has(m.reaction_to) || reactions.latest.get(m.reaction_to)?.get(m.reactor)?.id !== m.id)
      )
        continue
      const prev = list.at(-1)?.at(-1)
      if (
        prev &&
        prev.kind === 'image' &&
        !prev.sticker &&
        !m.sticker &&
        !prev.buttons.length &&
        !m.buttons.length &&
        !prev.edited &&
        !m.edited &&
        !reactions.badges.has(prev.id) &&
        !reactions.badges.has(m.id) &&
        m.kind === 'image' &&
        prev.sender === m.sender &&
        prev.forwarded === m.forwarded &&
        prev.available &&
        m.available &&
        !m.quote &&
        !prev.text &&
        !m.text &&
        Date.parse(m.at) - Date.parse(prev.at) < 90000
      )
        list[list.length - 1].push(m)
      else list.push([m])
    }
    return list
  })
  let now = $state(Date.now())
  const latest = $derived(chunks.at(-1)?.at(-1))
  async function edit(values: Partial<Chat>) {
    await api(endpoint('edit', { chat: chat.edit_jid ?? jid }), values)
    changed()
    const row = data.items.find((c) => c.jid === jid)
    if (row) Object.assign(row, values)
  }
  function draft(value: string) {
    notes = value
    noteStatus = 'Editing'
    sessionStorage.setItem(key, value)
    clearTimeout(timer)
    timer = setTimeout(queue, 450)
  }
  function queue() {
    clearTimeout(timer)
    const value = notes
    noteStatus = 'Saving…'
    const task = (queues.get(key) ?? Promise.resolve()).then(async () => {
      try {
        await edit({ notes: value })
        if (sessionStorage.getItem(key) === value) sessionStorage.removeItem(key)
        if (notes === value) noteStatus = 'Saved'
      } catch {
        if (notes === value) noteStatus = 'Retry save'
      }
    })
    queues.set(key, task)
    void task.then(() => {
      if (queues.get(key) === task) queues.delete(key)
    })
  }
  async function change(values: Partial<Chat>) {
    action = true
    problem = ''
    try {
      await edit(values)
      editing = false
      if ('project_id' in values) moved(values.project_id || 'unsorted')
    } catch (e) {
      problem = (e as Error).message
    } finally {
      action = false
    }
  }
  async function star(m: Message) {
    const on = !starred.has(m.id)
    action = true
    problem = ''
    try {
      await api(endpoint('star', { chat: m.chat, mid: m.id, on: String(on) }), {})
      changed()
      if (on) data.stars.unshift({ chat: m.chat, id: m.id })
      else data.stars = data.stars.filter((x) => x.chat !== m.chat || x.id !== m.id)
    } catch (e) {
      problem = (e as Error).message
    } finally {
      action = false
    }
  }
  let tipDismissed = $state(false)
  const copyLabel = $derived(chat.group ? 'Copy group name' : 'Copy contact name')
  async function openDesktop() {
    tipDismissed = true
    action = true
    problem = ''
    try {
      if (chat.desktop_mode === 'search') {
        try {
          await navigator.clipboard.writeText(chat.name)
        } catch {
          problem = 'Could not copy the chat name. Search for it in WhatsApp.'
        }
      }
      await api(endpoint('open'), {})
    } catch (e) {
      problem = (e as Error).message
    } finally {
      action = false
    }
  }
  async function archive() {
    const archived = !chat.archived
    const verb = archived ? 'Archive' : 'Unarchive'
    if (!confirm(verb + ' “' + title(chat) + '”?\n\nThis change will sync to WhatsApp on your devices.'))
      return
    await updateChat('archive', { archived: String(archived) })
  }
  async function read(through: string) {
    await updateChat('read', { through })
  }
  async function updateChat(op: string, params: Record<string, string>) {
    action = true
    problem = ''
    try {
      await api(endpoint(op, params), {})
      changed()
      await refresh()
    } catch (e) {
      problem = (e as Error).message
    } finally {
      action = false
    }
  }
  async function getFile(m: Message) {
    busy = m.id
    problem = ''
    try {
      await api(endpoint('download', { chat: m.chat, mid: m.id }), {})
      m.available = true
    } catch (e) {
      problem = (e as Error).message
    } finally {
      busy = ''
    }
  }
  function show(m: Message) {
    viewing = m
    zoom = false
    lightbox.showModal()
  }
  function step(n: number) {
    const i = images.findIndex((x) => x.id === viewing?.id)
    viewing = images[(i + n + images.length) % images.length]
    zoom = false
  }
  function focus(id: string) {
    if (!wide) panel = false
    const target = messages.find((m) => m.id === id)?.reaction_to
    if (target && idsLoaded.has(target)) id = target
    const index = chunks.findIndex((a) => a.some((m) => m.id === id))
    const row = box.querySelector<HTMLElement>('[data-order="' + index + '"]')
    if (!row) {
      if (id !== around) jump(jid, id)
      else problem = 'Message unavailable in this archive.'
      return
    }
    row.scrollIntoView({ block: 'center' })
    highlight = id
    clearTimeout(flash)
    flash = setTimeout(() => (highlight = ''), 1600)
  }
  function bottom() {
    box.scrollTop = box.scrollHeight
    below = false
  }
  // Keep invalidations that arrive while another page is in flight.
  let dirty = new Set<string>()
  let loadedPages = 1
  let reset = false
  $effect(() => {
    if (!data.changes) reset = true
    else for (const id of data.changes[jid] ?? []) dirty.add(id)
  })
  async function load(mode: 'start' | 'older' | 'refresh') {
    if (pending) return
    pending = true
    error = ''
    loading = mode === 'start'
    older = mode === 'older'
    const stamp = chat.at
    const changedIds = dirty
    const reloadHistory = reset
    if (!older) {
      dirty = new Set()
      reset = false
    }
    try {
      const sources = chat.broadcasts ?? []
      const context = sources.some((b) => b.ids.includes(around)) ? '' : around
      const [result, extras] = await Promise.all([
        api<Page>(endpoint('messages', { around: context, cursor: older ? cursor : '' })),
        Promise.all(
          (older || context ? [] : sources).map(async (source) => {
            const page = await api<Page>(endpoint('messages', { chat: source.jid }))
            return page.items.filter((m) => source.ids.includes(m.id) && !m.mine)
          }),
        ),
      ])
      if (gone) return
      // Normally only the latest page changes. Revisit earlier pages only
      // if they contain a changed message or the change feed was reset.
      const refreshing = mode === 'refresh'
      const latestIds = new Set(result.items.map((m) => m.id))
      const history =
        refreshing &&
        !around &&
        (reloadHistory ||
          directMessages.some((m) => changedIds.has(m.id) && !latestIds.has(m.id)) ||
          (directMessages.length > 0 && !result.items.some((m) => idsLoaded.has(m.id))))
      let pages = 1
      if (history) {
        // Allow one page of new arrivals beyond the previously loaded range.
        const oldest = directMessages[0]?.id
        while (result.cursor && pages <= loadedPages && !result.items.some((m) => m.id === oldest)) {
          const page = await api<Page>(endpoint('messages', { cursor: result.cursor }))
          if (gone) return
          result.items.push(...page.items)
          result.cursor = page.cursor
          pages++
        }
      }
      const batch = result.items.reverse().sort((a, b) => Date.parse(a.at) - Date.parse(b.at))
      const newest = messages.at(-1)
      const hasNew = newest && batch.some((m) => !idsLoaded.has(m.id) && m.at >= newest.at && !m.reaction_to)
      const anchor = box.scrollHeight - box.scrollTop
      const follow = anchor - box.clientHeight < 80
      const top = box.getBoundingClientRect().top
      const visible =
        refreshing && !follow
          ? Array.from(box.querySelectorAll<HTMLElement>('.line')).find(
              (el) => el.getBoundingClientRect().bottom > top,
            )
          : undefined
      const offset = visible?.getBoundingClientRect().top ?? 0
      if (older) {
        loadedPages++
        const ids = new Set(directMessages.map((m) => m.id))
        directMessages = [...batch.filter((m) => !ids.has(m.id)), ...directMessages]
        cursor = result.cursor
      } else {
        last = stamp
        const first = directMessages.findIndex((m) => m.id === batch[0]?.id)
        if (refreshing && !history && !around && first > 0)
          directMessages = [...directMessages.slice(0, first), ...batch]
        else {
          loadedPages = pages
          directMessages = batch
          cursor = result.cursor
        }
      }
      if (!older) broadcasts = extras.flat()
      loading = false
      older = false
      await tick()
      if (gone) return
      if (mode === 'older') box.scrollTop = box.scrollHeight - anchor
      else if (around && !refreshing) focus(around)
      else if (!around && (mode === 'start' || follow)) bottom()
      else {
        if (visible?.isConnected) box.scrollTop += visible.getBoundingClientRect().top - offset
        if (hasNew && !around) below = true
      }
    } catch (e) {
      error = (e as Error).message
    } finally {
      pending = false
      loading = false
      older = false
    }
  }
  onMount(() => {
    void load('start')
    const clockTimer = setInterval(() => (now = Date.now()), 30000)
    const id = setInterval(() => {
      if (!document.hidden && (reset || dirty.size || (!around && last !== chat.at)) && !error)
        void load('refresh')
    }, 2000)
    return () => {
      gone = true
      clearTimeout(flash)
      clearInterval(clockTimer)
      clearInterval(id)
      if (noteStatus === 'Editing') queue()
    }
  })
</script>

{#snippet favorite(m: Message)}
  <button
    class="favorite"
    class:gold={starred.has(m.id)}
    title={starred.has(m.id) ? 'Unstar message' : 'Star message'}
    disabled={action}
    onclick={() => star(m)}
  >
    <Star />
  </button>
{/snippet}
{#snippet thumb(m: Message)}
  <img
    src={media(m, 'preview')}
    loading="lazy"
    alt={m.sticker ? 'Sticker' : m.filename || 'Photo'}
    onerror={(e) => {
      if (m.kind === 'pdf') e.currentTarget.setAttribute('hidden', '')
      else m.available = false
    }}
  />
{/snippet}
<div class="waReader grow" bind:clientWidth={width}>
  <div class="heading flex" class:unreadChat={!!chat.unread}>
    <button class="back" title="Back to chats" onclick={back}><ArrowLeft /></button>
    <div class="grow">
      {#if editing}
        <form
          class="flex"
          onsubmit={(e) => {
            e.preventDefault()
            void change({ title: rename.trim() })
          }}
        >
          <input
            class="grow"
            maxlength="160"
            placeholder={chat.name}
            aria-label="Personal title"
            bind:value={rename}
          /><button disabled={action}>Save</button><button
            type="button"
            title="Cancel"
            onclick={() => (editing = false)}
          >
            <X />
          </button>
        </form>
      {:else}
        <div class="flex">
          <b class="cut" dir="auto" title={title(chat)}>{title(chat)}</b><button
            title="Edit personal title"
            onclick={() => {
              rename = chat.title
              editing = true
            }}
          >
            <Pencil />
          </button>
        </div>
        <small class="cut">
          {#if chat.archived}<strong>Archived</strong> ·
          {/if}{#if chat.profile && chat.profile !== title(chat)}
            <span title="WhatsApp profile name">~<bdi>{chat.profile}</bdi></span> ·
          {/if}{chat.title
            ? chat.name
            : chat.group
              ? 'Group chat'
              : jid.endsWith('@broadcast')
                ? 'Broadcast'
                : jid.endsWith('@s.whatsapp.net')
                  ? '+' + jid.split('@')[0]
                  : 'Direct chat'}
        </small>
      {/if}
    </div>
    {#if !editing}
      <button
        class="assign"
        title="Change project"
        aria-label={'Change project · ' + (assigned?.name || 'Unsorted')}
        aria-haspopup="dialog"
        disabled={action}
        onclick={(e) => picker.show(e.currentTarget)}
      >
        {#if assigned}<span>{projectIcon(assigned)}</span>{/if}
        <span class="cut">{assigned?.name || 'Unsorted'}</span>
      </button>
      {#if viaDesktop}
        {#if chat.desktop_mode === 'direct' && chat.unread}
          <button
            title="Open this conversation in WhatsApp to mark the broadcast as read"
            disabled={action}
            onclick={openDesktop}
          >
            <ExternalLink />Read in WhatsApp
          </button>
        {/if}
      {:else}
        <button
          aria-label={chat.unread ? 'Mark as read' : 'Mark as unread'}
          title={chat.unread ? 'Mark as read through latest loaded incoming message' : 'Mark as unread'}
          disabled={action || !!(chat.unread && !incoming)}
          onclick={() => read(chat.unread ? incoming!.id : '')}
        >
          {#if chat.unread}<CheckCheck />Mark as read{:else}<Mail />{/if}
        </button>
      {/if}
      <button title={chat.archived ? 'Unarchive chat' : 'Archive chat'} disabled={action} onclick={archive}>
        {#if chat.archived}<ArchiveRestore />{:else}<Archive />{/if}
        <span class="optional">{chat.archived ? 'Unarchive' : 'Archive'}</span>
      </button>
      {#if chat.desktop_mode && !(viaDesktop && chat.unread && chat.desktop_mode === 'direct')}
        <div class="desktopAction" class:dismissed={tipDismissed}>
          <button
            class="external"
            disabled={action}
            onclick={openDesktop}
            onpointerenter={() => (tipDismissed = false)}
            onfocus={() => (tipDismissed = false)}
            aria-label={chat.desktop_mode === 'search'
              ? copyLabel + ' and open WhatsApp'
              : 'Open in WhatsApp'}
            aria-describedby="desktop-tip"
          >
            <ExternalLink />
          </button>
          <div id="desktop-tip" role="tooltip">
            {#if chat.desktop_mode === 'search'}
              <strong><Copy size={14} />{copyLabel} to clipboard</strong>
              <span>In WhatsApp, press <kbd>⌘F</kbd> then <kbd>⌘V</kbd></span>
            {:else}
              Open in WhatsApp
            {/if}
          </div>
        </div>
      {/if}
      <button title="Notes & details" class:on={showPanel} onclick={() => (panel = !showPanel)}>
        <PanelRight />
      </button>
    {/if}
  </div>
  {#if problem}<div class="warning">
      {problem}<button onclick={() => (problem = '')}>Dismiss</button>
    </div>{/if}
  {#if error}<div class="warning">{error}<button onclick={() => load('start')}>Reload</button></div>{/if}
  {#if around}<button class="latest" onclick={() => jump(jid)}>
      Viewing message context · Back to latest <ArrowDown />
    </button>{/if}
  <div class="readerBody grow">
    <div
      class="stream grow"
      bind:this={box}
      onscroll={() => {
        if (box.scrollTop + box.clientHeight >= box.scrollHeight - 60) below = false
      }}
    >
      {#if cursor}<button class="earlier" disabled={older} onclick={() => load('older')}>
          {older ? 'Loading…' : 'Load earlier messages'}
        </button>{/if}
      {#if loading}<p>Loading conversation…</p>{:else if !messages.length && !error}<p>
          No messages in the local archive.
        </p>{/if}
      {#each chunks as group, i (group[0].id)}
        {@const m = group[0]}
        {@const previous = chunks[i - 1]?.at(-1)}
        {@const gap = previous ? Date.parse(m.at) - Date.parse(previous.at) : 0}
        {#if !previous || gap > 86400000 || new Date(previous.at).toDateString() !== new Date(m.at).toDateString()}
          {@const day = new Date(m.at).toLocaleDateString('en-US', {
            weekday: 'long',
            month: 'short',
            day: 'numeric',
            year: 'numeric',
          })}
          {#if gap > 86400000}
            <div class="gapLine"><span>{elapsed(gap)} later · {day}</span></div>
          {:else}
            <div class="day">{day}</div>
          {/if}
        {/if}
        <div
          class="line"
          data-order={i}
          class:mine={m.mine}
          class:flash={group.some((x) => x.id === highlight)}
        >
          <div class="bubble" class:sticker={m.sticker && m.available}>
            {#if chat.group && !m.mine}
              <div class="author" style:--accent={authorColor(m.sender)}>
                <span class="byline">
                  <bdi>{m.sender}</bdi>{#if m.sender_phone}<small dir="ltr">{m.sender_phone}</small>{/if}
                </span>
                {#if m.sender_profile}<small class="profile" title="WhatsApp profile name">
                    ~<bdi>{m.sender_profile}</bdi>
                  </small>{/if}
                {#if m.sender_label}<bdi class="memberLabel">{m.sender_label}</bdi>{/if}
              </div>
            {/if}
            {#if m.forwarded}
              <div class="forwarded"><Forward aria-hidden="true" />Forwarded</div>
            {/if}
            {#if m.quote}<button
                class="quoted reply"
                style:--accent={authorColor(m.quoted_by)}
                disabled={!m.quote_id}
                onclick={() => focus(m.quote_id)}
              >
                {#if m.quoted_by}<span class="byline">
                    <bdi>{m.quoted_by}</bdi>{#if m.quoted_phone}<small dir="ltr">{m.quoted_phone}</small>{/if}
                  </span>{/if}
                {#if m.quoted_profile}<small class="profile" title="WhatsApp profile name">
                    ~<bdi>{m.quoted_profile}</bdi>
                  </small>{/if}
                <span class="quoteText" dir="auto">{m.quote}</span>
              </button>{/if}
            {#if m.kind && !m.available}
              <button class="file" disabled={!!busy} onclick={() => getFile(m)}>
                <Download /><span class="cut">
                  {busy === m.id ? 'Fetching…' : 'Fetch ' + (m.filename || m.kind)}
                </span>
              </button>
            {:else if m.sticker}
              <button class="stickerImage" title="View sticker" onclick={() => show(m)}>
                {@render thumb(m)}
              </button>
            {:else if m.kind === 'image'}
              <div class="album" class:single={group.length === 1}>
                {#each group.slice(0, 4) as photo, n}
                  <button title="View photo" onclick={() => show(photo)}>
                    {@render thumb(photo)}{#if n === 3 && group.length > 4}<span>
                        +{group.length - 4}
                      </span>{/if}
                  </button>
                {/each}
              </div>
            {:else if m.kind === 'audio'}
              <audio controls preload="none" src={media(m)}></audio>
            {:else if m.kind === 'video'}
              <video controls preload="none" src={media(m)}><track kind="captions" /></video>
            {:else if m.kind === 'pdf'}
              <button class="doc" title="Preview PDF" onclick={() => show(m)}>
                {@render thumb(m)}<span class="flex">
                  <FileText /><span class="cut">{m.filename || 'PDF'}</span>
                </span>
              </button>
            {:else if m.kind}<a class="file" download href={media(m, 'download')}>
                <Download />{m.filename || 'Download file'}
              </a>{/if}
            {#if m.reaction_to}
              <button class="quoted" onclick={() => focus(m.reaction_to)}>
                {m.emoji} · View original message
              </button>
            {:else if m.text}
              <MessageText {m} />
            {/if}
            {#if m.buttons.length}
              <div class="business">
                {#each m.buttons as button}
                  {#if button.url}
                    <a href={button.url} target="_blank" rel="noopener noreferrer">
                      <ExternalLink /><bdi>{button.label}</bdi>
                    </a>
                  {:else}
                    <span dir="auto">{button.label}</span>
                  {/if}
                {/each}
                {#if m.buttons.some((b) => !b.url)}<small>Reply options · View only</small>{/if}
              </div>
            {/if}
            <div class="stamp">
              {#if m.edited}<em>edited</em>{/if}
              {#if m.kind && m.available}<a download href={media(m, 'download')} title="Download attachment">
                  <Download />
                </a>{/if}{clock(m.at)}
            </div>
            {#if reactions.badges.has(m.id)}
              <div class="reactions">
                {#each reactions.badges.get(m.id)! as [emoji, names]}
                  <span title={names.join(', ')} aria-label={emoji + ' ' + names.join(', ')}>
                    {emoji}{names.length > 1 ? ' ' + names.length : ''}
                  </span>
                {/each}
              </div>
            {/if}
          </div>
          <div class="messageActions">
            {@render favorite(m)}
            {#if m.eligible && !m.chat.endsWith('@broadcast')}<button
                title="Mark read through here"
                disabled={action}
                onclick={() => read(m.id)}
              >
                <CheckCheck />
              </button>{/if}
          </div>
        </div>
      {/each}
      {#if latest && !around}
        {@const age = elapsed(now - Date.parse(latest.at))}
        <div class="gapLine">{age === 'just now' ? age : age + ' ago'}</div>
      {/if}
      {#if below}<button class="down" onclick={bottom}><ArrowDown />New messages</button>{/if}
    </div>
    {#if showPanel}
      {#if !wide}<button class="veil" aria-label="Close details" onclick={() => (panel = false)}
        ></button>{/if}
      <div class="detailsPane">
        {#if !wide}<button class="close" onclick={() => (panel = false)}><X />Close</button>{/if}
        <PrivateNotes {notes} {noteStatus} {queue} {draft} />
        {#if files.length || images.length}
          <h3><Paperclip />Shared media</h3>
          {#if folded.size}
            <button
              class="versions"
              aria-pressed={showVersions}
              title="Similar photos and videos are grouped by default. The higher resolution is shown."
              onclick={async () => {
                const follow = box.scrollHeight - box.scrollTop - box.clientHeight < 60
                showVersions = !showVersions
                await tick()
                if (follow) bottom()
              }}
            >
              {showVersions
                ? 'Hide other versions'
                : `Show ${folded.size} other version${folded.size === 1 ? '' : 's'}`}
            </button>
          {/if}
          <div class="tiles">
            {#each images.slice(-3) as photo, i}<button title="Open gallery" onclick={() => show(photo)}>
                {@render thumb(photo)}{#if i === 2 && images.length > 3}<span>+{images.length - 3}</span>{/if}
              </button>{/each}
          </div>
          {#each files.slice(-8).reverse() as file}
            <button
              class="asset"
              onclick={() => (file.kind === 'pdf' && file.available ? show(file) : focus(file.id))}
            >
              {#if file.kind === 'audio'}<Mic
                />{:else if file.kind === 'pdf' && file.available}{@render thumb(file)}{:else}<FileText
                />{/if}
              <span class="grow cut">
                {file.filename || (file.kind === 'audio' ? 'Voice note' : file.kind)}<small>
                  {date(file.at)} · {clock(file.at)}
                </small>
              </span><ChevronRight />
            </button>
          {/each}
        {/if}
        <h3><Star />Starred · {starred.size}</h3>
        {#each messages.filter((m) => starred.has(m.id)) as m}
          <button class="savedMsg" onclick={() => focus(m.id)}>
            <small>{date(m.at)} · {clock(m.at)}</small><span dir="auto">{preview(m)}</span>
          </button>
        {/each}
        {#if !starred.size}<small>Star a message to keep it here.</small>{/if}
        {#each [...starred].filter((id) => !messages.some((m) => m.id === id)) as id}<button
            class="asset"
            onclick={() => jump(jid, id)}
          >
            Open earlier star <ChevronRight />
          </button>{/each}
      </div>
    {/if}
  </div>
</div>
<svelte:window
  onkeydown={(e) => {
    if (e.key === 'Escape') tipDismissed = true
    if (!lightbox?.open || viewing?.kind !== 'image') return
    if (e.key === 'ArrowLeft') step(-1)
    if (e.key === 'ArrowRight') step(1)
  }}
/>
<ProjectPopup
  bind:this={picker}
  {data}
  current={chat.project_id}
  choose={(id) => change({ project_id: id === 'unsorted' ? null : id })}
/>
<dialog bind:this={lightbox} onclose={() => (viewing = undefined)} aria-label="Attachment preview">
  {#if viewing}
    {@const m = viewing}
    <div class="flex">
      <b class="grow cut">{m.filename || (m.kind === 'image' ? 'Photo' : 'PDF')}</b>
      {#if m.kind === 'image'}<button title="Previous photo" onclick={() => step(-1)}>
          <ChevronLeft />
        </button>{images.findIndex((i) => i.id === m.id) + 1} / {images.length}<button
          title="Next photo"
          onclick={() => step(1)}
        >
          <ChevronRight />
        </button>{:else}<small>First page</small>{/if}
      {@render favorite(m)}<button title="Zoom" onclick={() => (zoom = !zoom)}><ZoomIn /></button>
      <a download href={media(m, 'download')} title="Download"><Download /></a><button
        title="Close"
        onclick={() => lightbox.close()}
      >
        <X />
      </button>
    </div>
    <div class="viewer" class:zoom>
      <img src={media(m)} alt="Preview unavailable. Use Download to open the attachment." />
    </div>
  {/if}
</dialog>

<style>
  .versions {
    color: var(--green);
    font-size: 12px;
    padding: 4px 0;
    margin-bottom: 6px;
  }
  .versions:hover {
    text-decoration: underline;
  }

  .waReader {
    position: relative;
    display: flex;
    flex-direction: column;
    min-height: 0;
    container-type: inline-size;
    background: #f4f7f6;
  }
  .heading {
    background: white;
    border-bottom: 1px solid var(--line);
    padding: 10px 18px;
    min-height: 66px;
    gap: 9px;
  }
  .heading b {
    font-size: 16px;
  }
  .heading small,
  small,
  .stamp {
    font-size: 12px;
    color: var(--mut);
  }
  .desktopAction {
    position: relative;
    flex: none;
  }
  #desktop-tip {
    visibility: hidden;
    position: absolute;
    z-index: 4;
    top: calc(100% + 8px);
    right: -6px;
    width: max-content;
    max-width: calc(100cqw - 62px);
    padding: 9px 12px;
    background: #233430;
    color: white;
    border-radius: 9px;
    box-shadow: 0 4px 14px #12292124;
    font-size: 13px;
    line-height: 1.5;
  }
  #desktop-tip::before {
    content: '';
    position: absolute;
    inset: -8px 0 auto;
    height: 8px;
    background:
      linear-gradient(135deg, transparent 50%, #233430 50%) right 22px bottom / 6px 6px no-repeat,
      linear-gradient(225deg, transparent 50%, #233430 50%) right 16px bottom / 6px 6px no-repeat;
  }
  .desktopAction:not(.dismissed):is(:hover, :has(:focus-visible)) #desktop-tip {
    visibility: visible;
    transition: visibility 0s 180ms;
  }
  #desktop-tip strong {
    display: flex;
    align-items: center;
    gap: 7px;
    font-weight: 600;
    margin-bottom: 5px;
  }
  #desktop-tip :global(svg) {
    color: #99e0c6;
  }
  #desktop-tip span {
    color: #d3dfdb;
  }
  #desktop-tip kbd {
    font-size: 12px;
    color: white;
    background: #ffffff12;
    border-color: #ffffff38;
    padding: 1px 4px;
  }
  .heading .external {
    display: flex;
    padding: 6px;
    color: var(--green);
    border-radius: 7px;
  }
  .external:hover {
    background: #deeee9;
  }
  .heading button {
    color: #455650;
    font-size: 13px;
    flex: none;
  }
  .heading .grow button {
    padding: 3px;
  }
  .heading .grow :global(svg) {
    width: 14px;
  }
  .heading .assign,
  .heading .on {
    background: #deeee9;
    color: var(--green);
    border-radius: 7px;
  }
  .heading .assign {
    display: flex;
    gap: 7px;
    max-width: min(135px, 29%);
    padding: 7px 9px;
    align-items: center;
    font-weight: 600;
  }
  .readerBody {
    display: flex;
    min-height: 0;
  }
  .stream,
  .detailsPane {
    overflow: auto;
    scrollbar-width: thin;
    scrollbar-color: #c8d7d1 transparent;
  }
  .stream {
    padding: 12px clamp(11px, 2cqw, 30px) 22px;
    overflow-anchor: none;
  }
  .detailsPane {
    width: clamp(244px, 28cqw, 316px);
    background: #fafcfb;
    border-left: 1px solid var(--line);
    padding: 4px 16px 22px;
    flex: none;
  }
  .detailsPane :global(.pad) {
    background: white;
  }
  .detailsPane h3 {
    font-size: 14px;
    display: flex;
    align-items: center;
    gap: 8px;
    border-top: 1px solid var(--line);
    padding-top: 18px;
    margin: 18px 0 12px;
  }
  .line {
    display: flex;
    align-items: center;
    gap: 3px;
    margin: 6px auto;
    max-width: 790px;
  }
  .mine {
    flex-direction: row-reverse;
  }
  .bubble {
    background: white;
    border: 1px solid #dfe7e3;
    box-shadow: 0 1px 2px #17392912;
    max-width: min(82%, 605px);
    border-radius: 4px 14px 14px 14px;
    padding: 9px 13px 5px;
    min-width: 0;
    overflow-wrap: anywhere;
  }
  .bubble:has(.reactions) {
    margin-bottom: 16px;
  }
  .reactions {
    display: flex;
    flex-wrap: wrap;
    gap: 3px;
    margin: 1px -5px -20px;
  }
  .mine .reactions {
    justify-content: flex-end;
  }
  .reactions span {
    font-size: 14px;
    line-height: 20px;
    padding: 1px 6px;
    border: 1px solid var(--line);
    border-radius: 16px;
    background: white;
    box-shadow: 0 1px 3px #17392914;
  }
  .mine .bubble {
    background: #dcf1e7;
    border-color: #d1e9df;
    border-radius: 14px 4px 14px 14px;
  }
  .stamp {
    display: flex;
    align-items: center;
    justify-content: end;
    font-size: 11px;
    gap: 5px;
    margin-top: 3px;
  }
  .stamp a {
    padding: 1px;
  }
  .stamp :global(svg) {
    width: 13px;
    height: 13px;
  }
  .author {
    margin-bottom: 5px;
  }
  .byline {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    justify-content: space-between;
    gap: 2px 12px;
    font-size: 14px;
    font-weight: 700;
    color: var(--accent);
  }
  .byline small {
    font-size: 12px;
    color: #636866;
    font-weight: 400;
  }
  .profile {
    display: block;
    font-weight: 400;
    margin-top: 1px;
  }
  .memberLabel {
    display: block;
    width: fit-content;
    margin-top: 3px;
    padding: 2px 7px;
    border-radius: 10px;
    font-size: 12px;
    color: #156545;
    background: #eaf7ee;
  }
  .bubble.sticker {
    background: transparent;
    border: none;
    box-shadow: none;
    padding: 0;
  }
  .stickerImage {
    display: block;
    padding: 0;
    background: transparent;
  }
  .stickerImage img {
    display: block;
    width: 144px;
    max-width: 100%;
    height: 144px;
    object-fit: contain;
  }
  .business {
    display: grid;
    margin-top: 10px;
    gap: 4px;
  }
  .business a {
    color: var(--green);
    background: var(--pale);
    font-weight: 600;
  }
  .business a:hover {
    background: #dcefe7;
  }
  .business span {
    border-top: 1px solid var(--line);
    padding: 6px 0;
  }
  .forwarded {
    display: flex;
    align-items: center;
    gap: 5px;
    margin-bottom: 4px;
    color: #606d69;
    font-size: 13px;
    font-style: italic;
  }
  .forwarded :global(svg) {
    width: 14px;
    height: 14px;
  }
  .quoted {
    background: #112b200d;
    display: block;
    text-align: start;
    width: 100%;
    padding: 8px;
    font-size: 13px;
    color: #415750;
    margin-bottom: 6px;
  }
  .quoted.reply {
    border-left: 4px solid var(--accent);
    border-radius: 9px;
    padding: 9px 11px;
    background: #f5f5f6;
    color: #383d40;
    font-size: 14px;
    font-weight: 400;
    line-height: 1.4;
    opacity: 1;
  }
  .mine .quoted.reply {
    background: #12352c0d;
  }
  .quoted.reply:enabled:hover {
    background: #12282a14;
  }
  .quoteText {
    text-align: start;
    margin-top: 2px;
  }
  .quoteText,
  .savedMsg span {
    display: -webkit-box;
    line-clamp: 3;
    -webkit-line-clamp: 3;
    -webkit-box-orient: vertical;
    overflow: hidden;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }
  .flash .bubble {
    box-shadow: 0 0 0 3px #cba23d73;
  }
  .messageActions {
    display: flex;
    flex-direction: column;
  }
  .messageActions button {
    padding: 5px;
    color: #71847f;
  }
  .messageActions :global(svg) {
    width: 15px;
    height: 15px;
  }
  .messageActions button:hover {
    background: #e6eee9;
  }
  button.gold :global(svg) {
    color: #b97f21;
    fill: #f6c65c;
  }
  @media (hover: hover) {
    .line:not(:hover, :focus-within) .messageActions button:not(.gold) {
      opacity: 0;
    }
  }
  .gapLine {
    max-width: 790px;
    margin-inline: auto;
    text-align: center;
  }
  .gapLine:last-child {
    margin-bottom: 0;
  }
  .day,
  .earlier,
  .down {
    width: max-content;
    margin: 10px auto 16px;
    background: #e5ece9;
    color: #536660;
    border-radius: 16px;
    font-size: 12px;
    padding: 5px 12px;
    font-weight: 550;
  }
  .earlier {
    display: flex;
    background: white;
    color: var(--green);
  }
  .down {
    position: sticky;
    bottom: 0;
    display: flex;
    background: var(--green);
    color: white;
  }
  .warning,
  .latest {
    padding: 8px 12px;
    text-align: center;
    background: #fff4df;
  }
  .latest {
    background: #e6f0eb;
    color: var(--green);
  }
  .back {
    display: none;
  }
  .bubble:has(.album, .doc, audio, video) {
    width: 340px;
    padding: 5px;
  }
  .bubble:has(.album, .doc, audio, video) :is(.stamp, :global(.text), .author, .forwarded) {
    padding-inline: 6px;
  }
  .album,
  .tiles {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 3px;
    overflow: hidden;
    border-radius: 8px;
  }
  .single {
    grid-template-columns: 1fr;
  }
  .tiles {
    grid-template-columns: repeat(3, minmax(0, 1fr));
    margin-bottom: 8px;
  }
  .album button,
  .tiles button {
    padding: 0;
    position: relative;
    overflow: hidden;
    width: 100%;
    aspect-ratio: 1.3;
    border-radius: 0;
  }
  .single button {
    aspect-ratio: 1.1;
  }
  .tiles button {
    aspect-ratio: 1;
  }
  .album img,
  .tiles img {
    height: 100%;
    width: 100%;
    object-fit: cover;
  }
  .album span,
  .tiles span {
    position: absolute;
    inset: 0;
    display: grid;
    place-items: center;
    background: #112a2270;
    color: white;
    font-size: 18px;
  }
  .asset,
  .savedMsg {
    width: 100%;
    justify-content: start;
    text-align: left;
    padding: 9px 3px;
    font-size: 13px;
  }
  .asset img {
    width: 34px;
    height: 44px;
    object-fit: cover;
    border: 1px solid var(--line);
  }
  .asset small,
  .savedMsg small {
    display: block;
    margin: 3px 0;
    font-weight: 400;
  }
  .savedMsg {
    display: block;
    font-size: 14px;
    line-height: 1.5;
    font-weight: 400;
  }
  .file {
    max-width: 100%;
    overflow-wrap: anywhere;
    color: var(--green);
  }
  audio,
  video {
    display: block;
    width: 100%;
    max-height: 320px;
  }
  .doc {
    padding: 0;
    overflow: hidden;
    display: block;
    background: #f2f6f4;
    width: 100%;
    text-align: left;
  }
  .doc img {
    width: 100%;
    height: 148px;
    object-fit: cover;
    object-position: top;
  }
  .doc .flex {
    padding: 10px;
  }
  .doc :global(svg) {
    color: #b44c44;
  }
  dialog {
    padding: 12px;
    border-radius: 14px;
    border: 1px solid var(--line);
    max-width: 95vw;
    width: 880px;
    max-height: 94dvh;
    color: inherit;
  }
  dialog::backdrop {
    background: #12211ec9;
  }
  dialog button,
  dialog a {
    padding: 6px;
  }
  .viewer {
    max-height: 78dvh;
    overflow: auto;
    margin-top: 5px;
  }
  .viewer img {
    display: block;
    margin: auto;
    max-width: 100%;
    max-height: 78dvh;
  }
  .viewer.zoom img {
    max-width: none;
    max-height: none;
  }
  .veil {
    position: absolute;
    inset: 0;
    z-index: 2;
    background: #132b2236;
    border-radius: 0;
  }
  .close {
    margin-left: auto;
    display: flex;
  }
  @container (max-width:790px) {
    .heading .optional {
      display: none;
    }
    .heading {
      padding-inline: 9px;
      gap: 4px;
    }
  }
  @container (max-width:704px) {
    .detailsPane {
      position: absolute;
      right: 0;
      inset-block: 0;
      z-index: 3;
      width: min(310px, 90%);
      box-shadow: -6px 0 25px #0001;
    }
  }
  @container (max-width:480px) {
    .heading.unreadChat {
      flex-wrap: wrap;
      flex-shrink: 0;
    }
    .heading.unreadChat > .grow {
      flex-basis: calc(100% - 50px);
    }
  }
  @container (max-width:440px) {
    .bubble :global(.text) {
      font-size: 15px;
    }
    .bubble {
      max-width: 89%;
    }
    .heading button {
      padding: 6px;
    }
    .heading .flex {
      gap: 4px;
    }
  }
  @media (max-width: 750px) {
    .back {
      display: flex;
    }
  }
</style>
