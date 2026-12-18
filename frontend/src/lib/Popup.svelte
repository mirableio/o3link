<script lang="ts">
  import { projectIcon } from './projectIcons'
  import MessageHeaders from './MessageHeaders.svelte'
  import { onMount, untrack } from 'svelte'
  import {
    Check,
    Archive,
    Inbox,
    Mail,
    MailOpen,
    X,
    Flag,
    Bell,
    Clock3,
    Hourglass,
    Folder,
    Tags,
    ExternalLink,
    Link2,
    Plus,
    ListTodo,
    Trash2,
    ChevronRight,
  } from '@lucide/svelte'
  import {
    api,
    levels,
    palette,
    swatchOrder,
    type Message,
    type Row,
    type Track,
    type Task,
    type Workspace,
    type Save,
    type Write,
    type Filters,
  } from './api'
  let {
    message,
    displayActions,
    write,
    writing,
    popup,
    data,
    f,
    save,
    filter,
    close,
    refresh,
  }: {
    message?: Message
    displayActions?: {
      modes: { label: string; active: boolean; disabled: boolean; run: () => void }[]
      resetView: () => void
      openOriginal: () => void
      zoomDomain?: string
    }
    write: Write
    writing: boolean
    popup: { mid?: string; kind: string; x: number; y: number; hover?: HTMLElement; r?: Row; track?: Track }
    data: Workspace
    f: Filters
    save: Save
    filter: (v: Filters) => void
    close: () => void
    refresh: () => Promise<void>
  } = $props()
  const { r, track, x, y, mid } = untrack(() => popup)
  let kind = $state(untrack(() => popup.kind)),
    panel: HTMLDivElement,
    input = $state<HTMLInputElement>()
  let term = $state(track?.name || ''),
    color = $state(track?.color || ''),
    target = $state(''),
    error = $state('')
  let taskTitle = $state(''),
    url = $state(''),
    source = $state('')
  let flags = $state<string[]>(untrack(() => (f.flags || '').split(',').filter(Boolean))),
    level = $state(untrack(() => f.priority || ''))
  const project = untrack(() => (r ? r.project_id : (track?.project_id ?? f.project)))
  let tracks = $derived(data.tracks.filter((t) => t.project_id === project && t.id !== track?.id))
  const match = (s: string) => s.toLowerCase().includes(term.trim().toLowerCase())
  const flagNames = [
    'Unread',
    'With files',
    'I sent last',
    'Recently sent',
    'Starred messages',
    'Archived',
    'With notes',
    'With links',
    'Without tasks',
  ]
  let selected = $state([...(r?.task_ids ?? [])])
  let purpose = $state(r?.reminder?.purpose || (r?.waiting_since ? 'follow_up' : 'reply'))
  function local(n: number) {
    return new Date(n - new Date(n).getTimezoneOffset() * 60000).toISOString().slice(0, 16)
  }
  let when = $state(local(r?.reminder?.due_at || Date.now() + 86400000))
  function tomorrow(days: number) {
    const d = new Date()
    d.setDate(d.getDate() + days)
    d.setHours(9, 0, 0, 0)
    when = local(+d)
  }
  onMount(() => {
    const { hover } = popup
    const observer = new ResizeObserver(() => {
      panel.style.left = Math.max(8, Math.min(x, innerWidth - panel.offsetWidth - 10)) + 'px'
      const limit = innerHeight - panel.offsetHeight - 10
      const above = hover ? hover.getBoundingClientRect().top - panel.offsetHeight - 3 : -1
      const top = y > limit && above >= 8 ? above : Math.min(y, limit)
      panel.style.top = Math.max(8, top) + 'px'
    })
    observer.observe(panel)
    if (!hover) {
      ;(input || panel.querySelector('button'))?.focus()
      return () => observer.disconnect()
    }
    // Allow crossing the small gap between the sender and its details.
    let timer: ReturnType<typeof setTimeout>
    function leave() {
      clearTimeout(timer)
      timer = setTimeout(() => {
        if (!panel.matches(':hover') && !hover?.matches(':hover')) close()
      }, 180)
    }
    hover.addEventListener('pointerleave', leave)
    panel.addEventListener('pointerleave', leave)
    const reader = hover.closest('#reader')
    reader?.addEventListener('scroll', close)
    return () => {
      clearTimeout(timer)
      observer.disconnect()
      hover.removeEventListener('pointerleave', leave)
      panel.removeEventListener('pointerleave', leave)
      reader?.removeEventListener('scroll', close)
    }
  })
  const zoomDomain = $derived(displayActions?.zoomDomain)
  const sender = $derived(message?.email.toLowerCase())
  let savingView = $state(false)
  async function setDisplay(key: string, value: number | string | null) {
    savingView = true
    try {
      await api('settings', { [key]: value })
      if (key.startsWith('view:')) displayActions?.resetView()
      await refresh()
      close()
    } catch (e) {
      error = (e as Error).message
    } finally {
      savingView = false
    }
  }
  async function change(fields: Record<string, unknown>) {
    if (!r) return
    try {
      await save(r, fields)
      close()
    } catch (e) {
      error = (e as Error).message
    }
  }
  async function storeTrack() {
    const t = await api<Track>('tracks', { id: track?.id, name: term, color, project_id: project })
    if (r) await change({ track_id: t.id })
    else {
      await refresh()
      close()
    }
  }
  async function remove() {
    if (
      !track ||
      !confirm(
        target
          ? 'Move conversations to the selected track and remove this track?'
          : 'Remove this track from all conversations?',
      )
    )
      return
    await api('tracks/' + track.id + '?target=' + target, undefined, 'DELETE')
    if (f.track === track.id) filter({ track: target })
    await refresh()
    close()
  }
  async function createTask() {
    const t = await api<Task>('tasks', {
      project_id: project || null,
      external_id: term.trim(),
      source,
      title: taskTitle,
      url,
    })
    await change({ task_ids: [...selected, t.id] })
  }
  function apply() {
    filter({
      flags: flags.join(','),
      priority: level,
      ...(flags.some((x) => ['Archived', 'Recently sent', 'I sent last'].includes(x))
        ? { view: 'All mail' }
        : {}),
    })
  }
</script>

<svelte:window
  onpointerdown={(e) => {
    if (!panel.contains(e.target as Node)) close()
  }}
  onkeydown={(e) => {
    if (e.key === 'Escape') {
      e.stopImmediatePropagation()
      close()
    }
  }}
/>
<div
  class="popup"
  class:large={kind === 'Filters' || kind === 'Message details'}
  bind:this={panel}
  role="dialog"
  aria-label={kind}
>
  {#if kind === 'Message details'}
    {#if !popup.hover}<button class="closeDetails" aria-label="Close" onclick={close}><X /></button>{/if}
  {:else if kind !== 'Actions'}<div class="flex">
      <b>{kind}</b><button class="right" aria-label="Close" onclick={close}><X /></button>
    </div>{/if}
  {#if error}<small class="warn">{error}</small>{/if}
  {#if kind === 'Message details' && message}
    <MessageHeaders {message} reserveClose={!popup.hover} />
  {:else if kind === 'Browse projects'}
    <div class="choices">
      {#each [{ id: '', name: 'All projects', slug: 'all', icon: data.settings.all_icon }, { id: 'unsorted', name: 'Unsorted', slug: 'unsorted', icon: data.settings.unsorted_icon }, ...data.projects] as p}
        <button
          class:chosen={(f.project || '') === p.id}
          onclick={() => filter({ project: p.id, track: '', task: '' })}
        >
          {projectIcon(p)}
          {p.name}
        </button>
      {/each}
    </div>
  {:else if kind === 'Browse tracks'}
    <input placeholder="Find a track" bind:this={input} bind:value={term} />
    <div class="choices">
      <button class:chosen={!f.track} onclick={() => filter({ track: '' })}>All tracks</button>
      {#each data.tracks.filter((t) => (!project || t.project_id === project) && match(t.name)) as t}
        <button class:chosen={f.track === t.id} onclick={() => filter({ track: t.id })}>
          <span class="trackdot" style:background={t.color}></span>{t.name}
          {#if !project}<small class="right">
              {data.projects.find((p) => p.id === t.project_id)?.name}
            </small>{/if}
        </button>
      {/each}
    </div>
  {:else if kind === 'Filters'}
    <div id="filterDraft">
      <div class="cap">Priority</div>
      <div class="levels">
        {#each ['Any', 'High', 'Medium', 'Low', 'None'] as label, i}<label>
            <input type="radio" value={i ? String(4 - i) : ''} bind:group={level} />{label}
          </label>{/each}
      </div>
      <div class="cap">Conversation</div>
      <div class="filterGrid">
        {#each flagNames as name}<label>
            <input type="checkbox" value={name} bind:group={flags} />{name}
          </label>{/each}
      </div>
      <div class="flex">
        <button
          onclick={() => {
            flags = []
            level = ''
          }}
        >
          Clear
        </button><button class="right primary" onclick={apply}>Apply filters</button>
      </div>
    </div>
  {:else if kind === 'Tasks'}
    <input placeholder="Find by task ID or title" bind:value={term} bind:this={input} />
    <div class="choices">
      {#if !r}<button onclick={() => filter({ task: '' })}>All tasks</button>{/if}
      {#each data.tasks.filter((t) => (!project || t.project_id === project || !t.project_id || selected.includes(t.id)) && match(t.external_id + ' ' + t.title + ' ' + t.source)) as t}
        <button
          class:chosen={r ? selected.includes(t.id) : f.task === t.id}
          onclick={() => {
            if (!r) filter({ task: t.id })
            else selected = selected.includes(t.id) ? selected.filter((k) => k !== t.id) : [...selected, t.id]
          }}
        >
          {t.external_id}
          {t.title}{#if selected.includes(t.id)}<Check class="right" />{/if}
        </button>
      {:else}<small>No matching tasks</small>{/each}
    </div>
    {#if r}<div class="flex">
        <button onclick={() => (kind = 'Link task')}><Plus />New task link</button><button
          class="primary right"
          onclick={() => change({ task_ids: selected })}
        >
          Save ({selected.length})
        </button>
      </div>{/if}
  {:else if kind === 'Link task'}
    <form
      onsubmit={(e) => {
        e.preventDefault()
        void createTask()
      }}
    >
      <input required placeholder="Task ID or short name" bind:value={term} /><input
        placeholder="Task title"
        bind:value={taskTitle}
      /><input placeholder="Source · Jira, Plane, local…" bind:value={source} /><input
        type="url"
        placeholder="https://…"
        bind:value={url}
      /><button class="primary">Link task</button>
    </form>
  {:else if kind === 'Edit track' || kind === 'New track'}
    <form
      onsubmit={(e) => {
        e.preventDefault()
        void storeTrack()
      }}
    >
      <input required placeholder="Track name" bind:value={term} bind:this={input} />
      <div class="dots">
        {#each swatchOrder as i}{@const c = palette[i]}<button
            type="button"
            title={c[0]}
            style:--dot={c[1]}
            onclick={() => (color = c[1])}
          >
            <span>
              {#if color === c[1]}<Check />{/if}
            </span>
          </button>{/each}
      </div>
      <div class="flex">
        <button type="button" onclick={() => (color = '')}>Default {color ? '' : '✓'}</button><button
          class="primary right"
          disabled={!term.trim()}
        >
          Save
        </button>
      </div>
    </form>
    {#if track}<hr />
      <select aria-label="Merge destination" bind:value={target}>
        <option value="">Remove track</option>{#each tracks as t}<option value={t.id}>
            Merge into {t.name}
          </option>{/each}
      </select><button onclick={remove}><Trash2 />{target ? 'Merge' : 'Remove'}</button>{/if}
  {:else if r}
    {#if kind === 'Message'}
      {#if displayActions}
        <div class="displayModes" role="group" aria-label="Message display">
          {#each displayActions.modes as mode}
            <button
              type="button"
              aria-pressed={mode.active}
              disabled={mode.disabled}
              onclick={() => {
                mode.run()
                close()
              }}
            >
              {mode.label}
            </button>
          {/each}
        </div>
      {/if}
      <div class="choices">
        <button
          disabled={writing}
          onclick={() => {
            close()
            void write(r, 'unread_from', mid)
          }}
        >
          <Mail />Mark unread from here
        </button>
        {#if sender?.includes('@') && displayActions}
          <label class="flex viewSetting">
            <span class="cut" title={sender}>Default for {sender}</span>
            <select
              aria-label={'Default view for ' + sender}
              disabled={savingView}
              value={data.settings.sender_views?.[sender] ?? ''}
              onchange={(e) => setDisplay('view:' + sender, e.currentTarget.value || null)}
            >
              <option value="">Auto</option>
              {#each displayActions.modes as mode}
                <option value={mode.label} disabled={mode.disabled}>{mode.label}</option>
              {/each}
            </select>
          </label>
        {/if}
        {#if zoomDomain}
          <label class="flex viewSetting">
            <span class="cut" title={zoomDomain}>Zoom for {zoomDomain}</span>
            <select
              disabled={savingView}
              value={data.settings.zoom[zoomDomain] ?? 100}
              onchange={(e) => setDisplay('zoom:' + zoomDomain, Number(e.currentTarget.value))}
            >
              {#each [80, 90, 100, 110, 120, 130, 140, 150, 175, 200] as percent}
                <option value={percent}>{percent}%</option>
              {/each}
            </select>
          </label>
        {/if}
        <button
          class="originalAction"
          onclick={() => {
            displayActions?.openOriginal()
            close()
          }}
        >
          Headers and original message
        </button>
      </div>
    {:else if kind === 'Actions'}
      <div class="choices">
        <button
          disabled={writing}
          onclick={() => {
            close()
            void write(r, r.in_inbox ? 'archive' : 'inbox')
          }}
        >
          {#if r.in_inbox}<Archive />Archive{:else}<Inbox />Move to Inbox{/if}
        </button>
        <button
          disabled={writing}
          onclick={() => {
            close()
            void write(r, r.unread_count ? 'read' : 'unread')
          }}
        >
          {#if r.unread_count}<MailOpen />Mark as read{:else}<Mail />Mark as unread{/if}
        </button>
        <hr />
        <button onclick={() => change({ reply_later: !r.reply_later_since })}>
          <Clock3 />Reply later{#if r.reply_later_since}<Check class="right" />{/if}
        </button>
        <button onclick={() => change({ waiting: !r.waiting_since })}>
          <Hourglass />Waiting{#if r.waiting_since}<Check class="right" />{/if}
        </button>
        <button onclick={() => (kind = 'Reminder')}>
          <Bell />{r.reminder ? 'Edit reminder' : 'Set reminder'}
        </button>
        <hr />
        {#each [['Project', Folder], ['Track', Tags], ['Tasks', ListTodo], ['Priority', Flag]] as pair}
          {@const Icon = pair[1] as typeof Flag}
          <button disabled={pair[0] === 'Track' && !r.project_id} onclick={() => (kind = String(pair[0]))}>
            <Icon />{pair[0]}<ChevronRight class="right" />
          </button>
        {/each}
        <hr />
        <button
          onclick={async () => {
            try {
              await navigator.clipboard.writeText(location.origin + '/mail/' + r.slug)
              close()
            } catch {
              error = 'Could not copy the conversation link.'
            }
          }}
        >
          <Link2 />Copy conversation link
        </button>
        <a href={r.gmail_url} target="_blank" rel="noreferrer"><ExternalLink />Open in Gmail</a>
      </div>
    {:else if kind === 'Priority'}
      <div class="choices">
        {#each [3, 2, 1, 0] as n}<button class={'pr' + n} onclick={() => change({ priority: n })}>
            <Flag fill={n ? 'currentColor' : 'none'} />{levels[n]}{#if (r.priority || 0) === n}<Check
                class="right"
              />{/if}
          </button>{/each}
      </div>
    {:else if kind === 'Project'}
      <div class="choices">
        {#each [...data.projects, { id: null, name: 'Unsorted', slug: 'unsorted', icon: data.settings.unsorted_icon }] as p}<button
            onclick={() => change({ project_id: p.id })}
          >
            {projectIcon(p)}
            {p.name}{#if p.id === r.project_id}<Check class="right" />{/if}
          </button>{/each}
      </div>
    {:else if kind === 'Track'}
      <input placeholder="Find or create a track" bind:this={input} bind:value={term} />
      <div class="choices">
        <button onclick={() => change({ track_id: null })}>No track</button>
        {#each tracks.filter((t) => match(t.name)) as t}<button onclick={() => change({ track_id: t.id })}>
            {t.name}{#if t.id === r.track_id}<Check class="right" />{/if}
          </button>{/each}
        {#if term.trim() && !tracks.some((t) => t.name.toLowerCase() === term.trim().toLowerCase())}<button
            onclick={() => (kind = 'New track')}
          >
            <Plus />Create “{term}”
          </button>{/if}
      </div>
    {:else if kind === 'Reminder'}
      <form
        onsubmit={(e) => {
          e.preventDefault()
          void change({ reminder: { due_at: +new Date(when), purpose } })
        }}
      >
        <select aria-label="Purpose" bind:value={purpose}>
          <option value="reply">Reply</option><option value="follow_up">Follow up</option>
        </select>
        <input type="datetime-local" required bind:value={when} />
        <div class="flex">
          {#each [1, 3, 7] as n}<button type="button" onclick={() => tomorrow(n)}>
              {n === 1 ? 'Tomorrow' : '+' + n + ' days'}
            </button>{/each}
        </div>
        <div class="flex">
          {#if r.reminder}<button type="button" onclick={() => change({ reminder: null })}>
              Clear
            </button>{/if}<button class="primary right">Set reminder</button>
        </div>
      </form>
    {/if}{/if}
</div>

<style>
  .viewSetting {
    padding: 6px 10px;
    gap: 10px;
  }
  .viewSetting select {
    width: 88px;
    flex: none;
    margin-left: auto;
    padding: 5px;
  }
  .originalAction {
    font-weight: 400;
  }
  .displayModes {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    padding: 3px;
    margin: 6px 0 10px;
    background: #f3f5f4;
    border-radius: 10px;
  }
  .displayModes button {
    padding: 8px 2px;
    font-size: 13px;
  }
  .displayModes button[aria-pressed='true'] {
    background: #dfeee8;
    color: #125b49;
    font-weight: 630;
  }

  .closeDetails {
    position: absolute;
    top: 6px;
    right: 6px;
    color: var(--mut);
  }
</style>
