<script module lang="ts">
  const positions = new Map<string, number>()
  const queues = new Map<string, Promise<void>>()
</script>

<script lang="ts">
  import { onMount, tick, untrack } from 'svelte'
  import { conversationLabels } from './labels'
  import Meeting from './Meeting.svelte'
  import MessageHeaders from './MessageHeaders.svelte'
  import MailLayout from './MailLayout.svelte'
  import RichText from './RichText.svelte'
  import { page } from '$app/state'
  import {
    ArrowLeft,
    Archive,
    Inbox,
    Mail,
    MailOpen,
    ArrowUp,
    ArrowDown,
    ChevronLeft,
    ChevronRight,
    Star,
    Signature,
    Quote,
    Paperclip,
    Download,
    ExternalLink,
    X,
    Check,
    Pencil,
    Flag,
    Clock3,
    Hourglass,
    Bell,
    Link2,
    NotebookPen,
    Ellipsis,
    Plus,
    GitPullRequest,
    GitMerge,
    GitCommitHorizontal,
    MessageSquare,
    CircleCheck,
    UserRoundCheck,
  } from '@lucide/svelte'
  import {
    api,
    date,
    time,
    elapsed,
    levels,
    showImages,
    type Message,
    type Workspace,
    type Detail,
    type Open,
    type Save,
    type Write,
  } from './api'
  let {
    write,
    writing,
    current,
    total,
    detail,
    data,
    open,
    save,
    now,
    view,
    back,
    prev,
    next,
    refresh,
  }: {
    write: Write
    writing: boolean
    current: number
    total: number
    detail: Detail
    data: Workspace
    open: Open
    save: Save
    now: number
    view: string
    back: () => void
    prev?: () => void
    next?: () => void
    refresh: () => Promise<void>
  } = $props()
  let r = $derived(detail.row),
    ms = $derived(detail.messages),
    tasks = $derived(data.tasks.filter((t) => r.task_ids.includes(t.id)))
  let latest = $derived(
    ms.findLastIndex((m) => m.unread) >= 0 ? ms.findLastIndex((m) => m.unread) : ms.length - 1,
  )
  let collapsedQuote = $state<string>()
  let previewDialog: HTMLDialogElement
  type PreviewTitle = 'Signature' | 'Quoted text' | 'Headers and original message'
  let preview = $state<{ message: Message; title: PreviewTitle }>()
  function showPreview(message: Message, title: PreviewTitle) {
    preview = { message, title }
    previewDialog.showModal()
  }
  const modes = ['Original', 'Reader', 'Plain'] as const
  type Mode = (typeof modes)[number]
  let overrides = $state<Record<string, Mode>>({})
  function available(m: Message, mode: Mode) {
    if (mode === 'Original') return !!m.html
    if (mode === 'Plain') return !m.event && !!m.body
    return !!(m.event || m.rich || (!raw && m.email.endsWith('@github.com')))
  }
  function displayMode(m: Message): Mode {
    const selected = overrides[m.id] ?? data.settings.sender_views?.[m.email.toLowerCase()]
    if (selected && available(m, selected)) return selected
    if (m.html && m.use_layout && !m.email.endsWith('@github.com')) return 'Original'
    return available(m, 'Reader') ? 'Reader' : m.body ? 'Plain' : m.html ? 'Original' : 'Plain'
  }
  export function displayActions(id: string) {
    const m = ms.find((message) => message.id === id)
    if (!m) return
    const current = displayMode(m)
    return {
      modes: modes.map((mode) => ({
        label: mode,
        active: current === mode,
        disabled: !available(m, mode),
        run() {
          overrides[id] = mode
        },
      })),
      resetView: () => delete overrides[id],
      openOriginal: () => showPreview(m, 'Headers and original message'),
      zoomDomain: current === 'Original' ? m.email.split('@')[1]?.toLowerCase() : undefined,
    }
  }
  let here = $state(0),
    hover = $state(-1),
    target = $derived(ms[hover < 0 ? here : hover]),
    panel = $state(false),
    files = $state(false),
    stars = $state(false),
    raw = $state(false)
  let reader: HTMLDivElement,
    editInput = $state<HTMLInputElement>(),
    editing = $state(false),
    title = $state('')
  let badges = $derived(conversationLabels(r, data.mail_labels[r.account_id]))
  const key = untrack(() => 'note-' + r.id)
  let notes = $state(untrack(() => sessionStorage.getItem(key) ?? r.notes)),
    noteStatus = $state(''),
    timer: ReturnType<typeof setTimeout>,
    url = $state(''),
    link = $state(''),
    adding = $state(false)
  function queue() {
    clearTimeout(timer)
    const value = notes,
      original = r
    noteStatus = 'Saving…'
    const task = (queues.get(key) ?? Promise.resolve()).then(async () => {
      try {
        await save(original, { notes: value })
        if (sessionStorage.getItem(key) === value) sessionStorage.removeItem(key)
        if (notes === value) noteStatus = 'Saved'
      } catch {
        noteStatus = 'Retry save'
      }
    })
    queues.set(key, task)
    void task.then(() => {
      if (queues.get(key) === task) queues.delete(key)
    })
  }
  function draft(value: string) {
    notes = value
    sessionStorage.setItem(key, notes)
    noteStatus = 'Editing'
    clearTimeout(timer)
    timer = setTimeout(queue, 450)
  }
  let notesBox: HTMLTextAreaElement
  export async function focusNotes() {
    if (!notesBox.getClientRects().length) panel = true
    await tick()
    notesBox.focus()
  }
  export async function rename() {
    editing = true
    title = heading
    await tick()
    editInput?.select()
  }
  async function commit(value: string) {
    const next = value.trim()
    const reset = !next || next === r.original_subject || (!r.personal_title && next === heading)
    if (
      reset &&
      r.personal_title &&
      !confirm(
        `Restore the original title?\n\n“${r.original_subject}”\n\nThis will remove your personal title.`,
      )
    ) {
      editInput?.focus()
      return
    }
    await save(r, { personal_title: reset ? '' : next })
    editing = false
  }
  let chosenWhileLoading = -1
  async function jump(i: number) {
    if (i < 0) return
    if (detail.pending) chosenWhileLoading = i
    panel = false
    here = i
    hover = -1
    await tick()
    document.getElementById('m' + ms[i]?.slug)?.scrollIntoView({ block: 'start' })
  }
  function position() {
    if (!detail.pending) positions.set(r.id, reader.scrollTop)
    const line = reader.getBoundingClientRect().top + 75
    let index = ms.findLastIndex(
      (m) => (document.getElementById('m' + m.slug)?.getBoundingClientRect().top ?? Infinity) <= line,
    )
    if (reader.scrollTop + reader.clientHeight >= reader.scrollHeight - 3) index = ms.length - 1
    here = Math.max(0, index)
  }
  // Reposition after placeholders expand, keeping the chosen target stable.
  let loading = untrack(() => detail.pending)
  $effect(() => {
    if (loading && !detail.pending) {
      loading = false
      untrack(() => {
        const target = ms.findIndex((m) => '#m' + m.slug === page.url.hash.toLowerCase())
        if (chosenWhileLoading >= 0) void jump(chosenWhileLoading)
        else if (target >= 0) void jump(target)
        else if (initialScroll !== undefined) reader.scrollTop = initialScroll
        else void jump(latest)
      })
    }
  })
  const initialScroll = untrack(() => positions.get(r.id))
  onMount(() => {
    if (sessionStorage.getItem(key) !== null) queue()
    const initial = initialScroll
    const idx = ms.findIndex((m) => '#m' + m.slug === location.hash.toLowerCase())
    if (idx >= 0) void jump(idx)
    else if (initial !== undefined) {
      reader.scrollTop = initial
      position()
    } else void jump(latest)
    return () => {
      if (noteStatus === 'Editing') queue()
    }
  })
  $effect(() => {
    const hash = page.url.hash
    untrack(() => {
      if (hash) void jump(ms.findIndex((m) => '#m' + m.slug === hash.toLowerCase()))
    })
  })
  async function star(m: Message) {
    const value = !m.starred
    await api('messages/' + m.id + '/star', { starred: value }, 'PUT')
    m.starred = value
    await refresh()
  }
  function name(m: Message) {
    return m.mine ? 'You' : m.name
  }
  function recipientSummary(m: Message) {
    const seen = new Set([m.email])
    const added = new Set(m.added_recipients?.map((person) => person.email))
    const people = []
    for (const field of ['to', 'cc']) {
      for (const person of m.recipients[field] ?? []) {
        if (!person.email || seen.has(person.email)) continue
        seen.add(person.email)
        const first = person.name?.trim().split(/\s+/)[0]
        people.push({
          label: person.mine ? 'you' : first || person.email.split('@')[0],
          cc: field === 'cc',
          added: added.has(person.email),
        })
      }
    }
    if (!m.mine && people.length === 1 && !people[0].cc && !people[0].added) return []
    // Keep To before Cc, giving newly added names the visible slots in each group.
    return people.sort((a, b) => Number(a.cc) - Number(b.cc) || Number(b.added) - Number(a.added))
  }
  function label(m: Message, i: number) {
    return i + 1 + ' · ' + name(m) + ' · ' + date(m.at) + ' ' + time(m.at)
  }
  function action(body: string) {
    return /merged pull request|merged #|^merged .* into /im.test(body)
      ? 'Merged'
      : /approved this pull request|approved these changes|approved this review/i.test(body)
        ? 'Approved'
        : /requested changes/i.test(body)
          ? 'Requested changes'
          : /pushed \d+ commit/i.test(body)
            ? 'Pushed commits'
            : 'Comment'
  }
  const pr = $derived(
    ms
      .map((m) => (m.activity?.url || m.body).match(/https:\/\/github\.com\/([\w.-]+\/[\w.-]+)\/pull\/(\d+)/))
      .find(Boolean),
  )
  const approvals = $derived(ms.filter((m) => action(m.body) === 'Approved').length)
  function eventIcon(verb: string) {
    if (verb.startsWith('merged')) return GitMerge
    if (verb.startsWith('approved')) return CircleCheck
    if (verb.startsWith('pushed')) return GitCommitHorizontal
    if (verb.startsWith('requested')) return UserRoundCheck
    if (verb.startsWith('opened')) return GitPullRequest
    return MessageSquare
  }
  let singleEvent = $derived(ms.length === 1 ? ms[0].event : null)
  let heading = $derived(
    !r.personal_title &&
      singleEvent?.title &&
      /^(?:accepted|declined|tentative|updated invitation|invitation|cancelled|canceled):/i.test(r.title)
      ? singleEvent.title
      : r.title,
  )
  function attachments(m: Message) {
    return m.files
      .map((file, index) => ({ ...file, index }))
      .filter((file) => !m.event || !file.name.toLowerCase().endsWith('.ics'))
  }
  function fileSize(bytes: number) {
    if (bytes < 1024) return bytes + ' B'
    if (bytes < 1024 ** 2) return Math.ceil(bytes / 1024) + ' KB'
    return (bytes / 1024 ** 2).toFixed(1) + ' MB'
  }
  function age(n: number) {
    const t = elapsed(now - n)
    return t === 'just now' ? t : t + ' ago'
  }
  async function add() {
    await save(r, { links: [...r.links, { url, title: link }] })
    url = ''
    link = ''
    adding = false
  }
</script>

<div class="bar mailToolbar" role="toolbar" aria-label="Conversation">
  <button class="backButton" onclick={back} title={'Back to ' + view}><ArrowLeft /></button>
  <button
    disabled={writing}
    title={r.in_inbox ? 'Archive (E)' : 'Move to Inbox'}
    onclick={() => write(r, r.in_inbox ? 'archive' : 'inbox')}
  >
    {#if r.in_inbox}<Archive />{:else}<Inbox />{/if}<span class="actionName gmailAction">
      {r.in_inbox ? 'Archive' : 'Move to Inbox'}
    </span>
  </button>
  <button
    disabled={writing}
    title={r.unread_count ? 'Mark as read (Shift+I)' : 'Mark as unread (Shift+U)'}
    onclick={() => write(r, r.unread_count ? 'read' : 'unread')}
  >
    {#if r.unread_count}<MailOpen />{:else}<Mail />{/if}<span class="actionName gmailAction">
      {r.unread_count ? 'Mark as read' : 'Mark as unread'}
    </span>
  </button>
  <span class="sep"></span>
  <button
    class={'pr pr' + (r.priority || 0)}
    title={levels[r.priority || 0]}
    onclick={(e) => open(e, 'Priority', r)}
  >
    <Flag fill={r.priority ? 'currentColor' : 'none'} /><span class="actionName">
      {r.priority ? levels[r.priority] : 'Priority'}
    </span>
  </button>
  <button
    class:labelLater={!!r.reply_later_since}
    title="Reply later"
    onclick={() => save(r, { reply_later: !r.reply_later_since })}
  >
    <Clock3 /><span class="actionName">Reply later</span>
  </button>
  <button
    class:labelLater={!!r.waiting_since}
    title="Waiting"
    onclick={() => save(r, { waiting: !r.waiting_since })}
  >
    <Hourglass /><span class="actionName">Waiting</span>
  </button>
  <button class:labelLater={!!r.reminder} title="Reminder" onclick={(e) => open(e, 'Reminder', r)}>
    <Bell /><span class="actionName">Reminder</span>
  </button>

  <button title="More actions" onclick={(e) => open(e, 'Actions', r)}><Ellipsis /></button>
  <span class="right"></span>
  {#if current >= 0}<span class="positionCount">{current + 1} of {total}</span>{/if}
  <button title="Previous" disabled={!prev} onclick={prev}><ChevronLeft /></button><button
    title="Next"
    disabled={!next}
    onclick={next}
  >
    <ChevronRight />
  </button>
</div>
<div class="titleLine">
  {#if editing}
    <form
      class="grow flex"
      onsubmit={(e) => {
        e.preventDefault()
        void commit(title)
      }}
    >
      <input
        class="grow inlineTitle"
        bind:value={title}
        bind:this={editInput}
        onkeydown={(e) => {
          if (e.key === 'Escape') editing = false
        }}
        aria-label="Personal title"
      /><button title="Save title"><Check /></button><button
        type="button"
        title="Cancel"
        onclick={() => (editing = false)}
      >
        <X />
      </button>
    </form>
  {:else}
    <div class="subjectGroup">
      <button class="subjectTitle" title="Rename conversation" onclick={rename}>
        <bdi dir="ltr">{heading}</bdi><Pencil />
      </button>
      {#each badges as badge}
        <bdi
          class="mailBadge"
          class:important={badge.id === 'IMPORTANT'}
          class:custom={badge.custom}
          title={badge.id === 'IMPORTANT' ? 'Marked important in Gmail' : undefined}
        >
          {badge.name}
        </bdi>
      {/each}
    </div>
    <a class="gmailLink" href={r.gmail_url} target="_blank" rel="noreferrer" title="Open in Gmail">
      <ExternalLink />
    </a>
  {/if}
</div>
{#if editing || r.personal_title}<div class="originalLine">
    <span>Original title</span><bdi>{r.original_subject}</bdi>
    {#if editing && r.personal_title}
      <button class="restore" onclick={() => commit('')}>Restore original</button>
    {/if}
  </div>{/if}
<div class="subbar">
  <button onclick={() => (panel = !panel)}>
    {ms.length}
    {ms.length === 1 ? 'message' : 'messages'}
  </button>{#if ms.length > 1}<button onclick={() => jump(latest)}>
      Latest{r.unread_count ? ' unread' : ''}
    </button>{/if}<button class="right" onclick={() => (panel = !panel)}>
    <NotebookPen />Notes & details
  </button>
</div>
<div id="reader" bind:this={reader} onscroll={position}>
  <div class="page">
    <div class="thread">
      {#if detail.warning || r.unavailable_at}<div class="warn">
          {detail.warning || 'Unavailable in Gmail. Local information is preserved.'}
        </div>{/if}
      {#if r.kind === 'github'}<div class="flex ghHeading">
          <GitPullRequest />{#if pr}<a href={pr[0]} target="_blank" rel="noreferrer">
              {pr[1]} #{pr[2]} ↗
            </a>{:else}<b>GitHub</b>{/if}
          {#if ms.some((m) => action(m.body) === 'Merged')}<b class="tag">Merged</b>{/if}
          {#if approvals}<span>{approvals} {approvals === 1 ? 'approval' : 'approvals'}</span>{/if}<button
            class="outline right"
            onclick={() => (raw = !raw)}
          >
            {raw ? 'Timeline' : 'Emails'}
          </button>
        </div>{/if}
      {#each ms as m, i (m.id)}
        {@const mode = displayMode(m)}
        {@const layout = mode === 'Original'}
        {@const github = mode === 'Reader' && !raw && m.email.endsWith('@github.com')}
        {@const activity = github && m.activity}
        {@const firstQuote = i === 0 && !activity && !layout && !!m.quote}
        {@const expanded = firstQuote && collapsedQuote !== m.id}
        {@const people = activity ? [] : recipientSummary(m)}
        {@const limit = people.length > 3 ? 2 : 3}
        {#if i > 0 && m.at - ms[i - 1].at > 86400000}<div class="gapLine">
            {elapsed(m.at - ms[i - 1].at)} later
          </div>{/if}
        <section
          id={'m' + m.slug}
          class="message"
          class:mine={m.mine}
          class:gh={github}
          class:timeline={!!activity}
        >
          <div class="flex mhead">
            {#if activity}
              {@const Icon = eventIcon(activity.verb)}
              <span class="markerIcon" class:merged={Icon === GitMerge} class:approved={Icon === CircleCheck}>
                <Icon />
              </span>
            {:else}
              <span class="avatar">
                {name(m)
                  .split(' ')
                  .slice(0, 2)
                  .map((s) => s[0])
                  .join('')
                  .toUpperCase()}
                {#if m.photo_id}
                  {#key m.photo_id}<img
                      alt=""
                      src={'/api/photos/' + m.photo_id}
                      loading="lazy"
                      onerror={(e) => e.currentTarget.setAttribute('hidden', '')}
                    />{/key}
                {/if}
              </span>
            {/if}
            <div class:recipientRow={people.length > 0} class:senderOnly={!people.length}>
              <button
                class="senderDetails"
                aria-label={'Show message details for ' +
                  name(m) +
                  people
                    .map((p) => (p.cc ? ', cc ' : ', to ') + (p.added ? 'new recipient ' : '') + p.label)
                    .join('')}
                aria-haspopup="dialog"
                onpointerenter={(e) => {
                  if (e.pointerType !== 'touch') open(e, 'Message details', r, undefined, m.id)
                }}
                onclick={(e) => open(e, 'Message details', r, undefined, m.id)}
              >
                <b class="cut" dir="auto">{name(m)}</b>
                {#if people.length}
                  <span class="recipients">
                    <span class="recipientNames cut">
                      → {#each people.slice(0, limit) as person, j}<span class:secondary={j > 0}>
                          {person.cc && !people[j - 1]?.cc ? (j ? ' · cc ' : 'cc ') : j ? ', ' : ''}<span
                            class:added={person.added}
                          >
                            {person.added ? '+ ' : ''}<bdi>{person.label}</bdi>
                          </span>
                        </span>{/each}
                    </span>
                    {#if people.length > limit}<span
                        class="extra"
                        class:added={people.slice(limit).some((p) => p.added)}
                      >
                        +{people.length - limit}
                      </span>{/if}
                    {#if people.length > 1}<span
                        class="compactCount"
                        class:added={people.slice(1).some((p) => p.added)}
                      >
                        +{people.length - 1}
                      </span>{/if}
                  </span>
                {/if}
                {#if !activity && i === ms.length - 1 && !m.mine && m.email && m.email !== name(m)}
                  <span class="cut senderAddress">&lt;{m.email}&gt;</span>
                {/if}
              </button>
            </div>
            {#if activity}
              <a
                class="activityLink"
                title="View on GitHub"
                href={activity.url}
                target="_blank"
                rel="noopener noreferrer"
              >
                {activity.verb}
              </a>
            {:else if github}<span class="tag">{action(m.body)}</span>{/if}
            {#if m.unread}<span class="unreadmark">Unread</span>{/if}
            <time class="right" title={new Date(m.at).toLocaleString()}>
              <span class="sentAt">
                {#if new Date(now).toDateString() !== new Date(m.at).toDateString()}{date(m.at)} ·
                {/if}{time(m.at)}
              </span>
            </time>
            <button class="messageStar" title="Star locally" aria-pressed={m.starred} onclick={() => star(m)}>
              <Star />
            </button>
            {#if !activity && !layout && (m.signature || m.signature_rich)}
              <button
                title="Signature"
                aria-label="Signature"
                aria-haspopup="dialog"
                onclick={() => showPreview(m, 'Signature')}
              >
                <Signature />
              </button>
            {/if}
            {#if !activity && !layout && m.quote}
              <button
                title={expanded ? 'Hide quoted text' : 'Show quoted text'}
                aria-label="Quoted text"
                aria-haspopup={firstQuote ? undefined : 'dialog'}
                aria-expanded={firstQuote ? expanded : undefined}
                onclick={() => {
                  if (firstQuote) collapsedQuote = expanded ? m.id : undefined
                  else showPreview(m, 'Quoted text')
                }}
              >
                <Quote />
              </button>
            {/if}
            <button
              title="Copy message link"
              onclick={() =>
                navigator.clipboard.writeText(location.origin + '/mail/' + r.slug + '#m' + m.slug)}
            >
              <Link2 />
            </button>
            <button title="Message actions" onclick={(e) => open(e, 'Message', r, undefined, m.id)}>
              <Ellipsis />
            </button>
          </div>
          {#if layout}
            <div class="letter rich">
              <MailLayout
                html={m.html}
                automatic={showImages(data.settings.images, m.email)}
                zoom={data.settings.zoom[m.email.split('@')[1]?.toLowerCase()] ?? 100}
              />
            </div>
          {:else if m.event}
            <Meeting event={m.event} message={m} showTitle={heading !== m.event.title} />
          {:else if activity}
            {#if activity.nodes.length}
              <div class="letter rich activityBody" class:push={activity.verb.startsWith('pushed')}>
                <RichText
                  nodes={activity.nodes}
                  subject=""
                  automatic={showImages(data.settings.images, m.email)}
                  github
                />
              </div>
            {/if}
          {:else if m.rich && !github && mode === 'Reader'}
            <div class="letter rich readerText" dir="auto">
              <RichText
                nodes={m.rich}
                subject={heading}
                automatic={showImages(data.settings.images, m.email)}
              />
            </div>
          {:else}
            <div class="letter" dir="auto">
              {#if github}
                {#each m.body.split(/\n-- ?\r?\nYou are receiving/)[0].split(/```(?:[\w+-]*\n)?/) as block, j}
                  {#if j % 2}<pre>{block}</pre>{:else}{#each block.split('`') as part, k}{#if k % 2}<code>
                          {part}
                        </code>{:else}{@render prose(part)}{/if}{/each}{/if}
                {/each}
              {:else}{@render prose(m.body)}{/if}
            </div>
          {/if}
          {#if expanded}
            <div class="letter firstQuote" dir="auto">
              {#if mode === 'Reader' && m.quote_rich}
                <div class="rich">
                  <RichText
                    nodes={m.quote_rich}
                    subject=""
                    automatic={showImages(data.settings.images, m.email)}
                  />
                </div>
              {:else}
                {@render prose(m.quote)}
              {/if}
            </div>
          {/if}
          {#if attachments(m).length}
            <div class="attachments" role="group" aria-label="Attachments">
              {#each attachments(m) as file}
                {@const type = file.name.match(/\.([a-z0-9]{1,5})$/i)?.[1].toUpperCase()}
                <a
                  href={'/api/messages/' + m.id + '/files/' + file.index}
                  download={file.name}
                  title={'Download ' + file.name}
                >
                  <span class="fileType" aria-hidden="true" data-type={type}>
                    {#if type}{type}{:else}<Paperclip />{/if}
                  </span>
                  <bdi>{file.name}</bdi>
                  <small>{fileSize(file.size)}</small>
                  <Download aria-label="Download" />
                </a>
              {/each}
            </div>
          {/if}
        </section>
        {#if i === ms.length - 1}<div class="gapLine">{age(m.at)}</div>{/if}
      {/each}
    </div>
    <div class="rail" class:visiblePanel={panel}>
      {#if panel}<button class="right" onclick={() => (panel = false)}><X />Close</button>{/if}
      {#if ms.length > 1}
        <div class="msgMap">
          <div class="mapHead">
            <b>{ms.length} messages</b>{#if ms.some((m) => m.starred)}<button
                class="starCount"
                onclick={() => (stars = !stars)}
              >
                <Star />{ms.filter((m) => m.starred).length}
              </button>{/if}<small class="right">{r.unread_count || 0} unread</small><button
              title="First"
              onclick={() => jump(0)}
            >
              <ArrowUp />
            </button><button title="Latest unread" onclick={() => jump(latest)}><ArrowDown /></button>
          </div>
          <div class="trail" role="group" aria-label="Messages">
            {#each ms as m, i}<button
                class:here={i === here}
                class:own={m.mine}
                class:new={m.unread}
                class:hasfile={!!attachments(m).length}
                class:marked={m.starred}
                aria-label={label(m, i)}
                onmouseenter={() => (hover = i)}
                onmouseleave={() => (hover = -1)}
                onclick={() => jump(i)}
              >
                {#if m.starred}<Star />{/if}
              </button>{/each}
          </div>
          {#if target}<div class="thumbdesc">
              {(hover < 0 ? here : hover) + 1} ·
              <span class:byMe={target.mine} class="cut">{name(target)}</span>
              · {date(target.at)}{#if attachments(target).length}<span class="fileHint">
                  <Paperclip />{attachments(target).length}
                </span>{/if}
            </div>{/if}
        </div>
        {#if stars}{#each ms as m, i}{#if m.starred}<button class="tiny" onclick={() => jump(i)}>
                <Star />{label(m, i)}
              </button>{/if}{/each}{/if}
      {/if}
      <div class="context">
        <div class="assignment">
          <div class="taskarea">
            {#each tasks as t}{#if t.url}<a
                  class="tag"
                  title={t.title}
                  href={t.url}
                  target="_blank"
                  rel="noreferrer"
                >
                  {t.external_id} ↗
                </a>{:else}<span class="tag" title={t.title}>{t.external_id}</span>{/if}{/each}<button
              class="tiny"
              onclick={(e) => open(e, 'Tasks', r)}
            >
              <Plus />Tasks
            </button>
          </div>
        </div>
        {#if r.waiting_since}<p>
            {r.response_received ? 'Reply received · ' : ''}Waiting since {date(r.waiting_since)} · {time(
              r.waiting_since,
            )}
          </p>{/if}
        {#if r.reminder}<button class="labelLater" onclick={(e) => open(e, 'Reminder', r)}>
            <Bell />{r.reminder.purpose === 'reply' ? 'Reply' : 'Follow up'} · {date(r.reminder.due_at)}
            {time(r.reminder.due_at)}
          </button>{/if}
        {#if ms.some((m) => attachments(m).length)}<button onclick={() => (files = !files)}>
            <Paperclip />{ms.reduce((n, m) => n + attachments(m).length, 0)} attachments
          </button>
          {#if files}{#each ms as m, i}{#each attachments(m) as file}<button
                  class="tiny"
                  onclick={() => jump(i)}
                >
                  {i + 1} · {file.name}
                </button>{/each}{/each}{/if}{/if}
        <div class="pad">
          <div class="flex">
            <b><NotebookPen />Private notes</b><button
              class="right mini"
              disabled={noteStatus !== 'Retry save'}
              onclick={queue}
            >
              {noteStatus}
            </button>
          </div>
          <textarea
            bind:this={notesBox}
            rows="4"
            value={notes}
            placeholder="Add a note…"
            oninput={(e) => draft(e.currentTarget.value)}
            onblur={() => {
              if (noteStatus === 'Editing') queue()
            }}></textarea>
        </div>
        {#each r.links as l, i}<div class="link flex">
            <a href={l.url} target="_blank" rel="noreferrer">{l.title || l.url} ↗</a><button
              class="right"
              title="Remove link"
              onclick={() => save(r, { links: r.links.filter((_, j) => i !== j) })}
            >
              <X />
            </button>
          </div>{/each}
        <button class="tiny" onclick={() => (adding = !adding)}><Link2 />Add link</button>
        {#if adding}<form
            class="linkForm"
            onsubmit={(e) => {
              e.preventDefault()
              void add()
            }}
          >
            <input placeholder="Label" bind:value={link} /><input
              type="url"
              required
              placeholder="https://…"
              bind:value={url}
            /><button class="primary">Save</button>
          </form>{/if}
      </div>
    </div>
  </div>
</div>
{#snippet prose(text: string)}{#each text.split(/(https?:\/\/[^\s<>"']+)/gi) as chunk, i}{#if i % 2}<a
        href={chunk}
        rel="noopener noreferrer"
        target="_blank"
      >
        {chunk}
      </a>{:else}{chunk}{/if}{/each}{/snippet}

<dialog
  class:originalPreview={preview?.title === 'Headers and original message'}
  bind:this={previewDialog}
  closedby="any"
  aria-labelledby="previewTitle"
  onclose={() => (preview = undefined)}
>
  <div class="flex">
    <strong id="previewTitle">{preview?.title}</strong>
    <button class="right" aria-label="Close" onclick={() => previewDialog.close()}><X /></button>
  </div>
  {#if preview}
    {@const m = preview.message}
    {#if preview.title === 'Headers and original message'}
      <div class="originalBody">
        <h2 dir="auto">{m.subject || '(No subject)'}</h2>
        <MessageHeaders message={m} />
        <hr />
        {#if m.html}
          <MailLayout
            html={m.html}
            automatic={showImages(data.settings.images, m.email)}
            zoom={data.settings.zoom[m.email.split('@')[1]?.toLowerCase()] ?? 100}
          />
        {:else}
          <div class="plainOriginal" dir="auto">
            {@render prose([m.body, m.signature, m.quote].filter(Boolean).join('\n\n'))}
          </div>
        {/if}
      </div>
    {:else}
      <div class="previewBody" dir="auto">
        {#if preview.title === 'Quoted text'}
          {@render prose(m.quote)}
        {:else if m.signature_rich && (displayMode(m) !== 'Plain' || !m.signature)}
          <div class="rich">
            <RichText
              nodes={m.signature_rich}
              subject=""
              automatic={showImages(data.settings.images, m.email)}
            />
          </div>
        {:else}
          {@render prose(m.signature)}
        {/if}
      </div>
    {/if}
  {/if}
</dialog>

<style>
  .message .letter.firstQuote {
    margin-top: 20px;
    padding-top: 16px;
    border-top: 1px solid var(--line);
    color: #465653;
    font-size: 15px;
    white-space: pre-wrap;
  }
  .firstQuote .rich {
    white-space: normal;
  }
  .senderOnly {
    display: contents;
  }
  .recipientRow {
    flex: 1;
    min-width: 0;
    container: sender / inline-size;
  }
  .recipientRow .senderDetails {
    max-width: calc(100% + 8px);
  }
  .recipients {
    display: flex;
    align-items: baseline;
    gap: 4px;
    min-width: 0;
    color: var(--mut);
    font-size: 13px;
    font-weight: 400;
  }
  .added {
    color: var(--green);
    font-weight: 500;
  }
  .compactCount {
    display: none;
  }
  @container sender (max-width: 520px) {
    .senderAddress {
      display: none;
    }
  }
  @container sender (max-width: 310px) {
    .recipients {
      font-size: 12px;
      gap: 3px;
    }
    .secondary,
    .extra {
      display: none;
    }
    .compactCount {
      display: inline;
    }
  }
  dialog {
    width: min(640px, 94vw);
    padding: 8px 20px 20px;
  }
  dialog.originalPreview {
    width: min(920px, 96vw);
    padding-inline: clamp(12px, 3vw, 24px);
  }
  .originalBody {
    max-height: 75dvh;
    overflow: auto;
    overscroll-behavior: contain;
    overflow-wrap: anywhere;
  }
  .originalBody h2 {
    margin: 12px 4px 18px;
    font-size: 19px;
  }
  .originalBody hr {
    border: 0;
    border-top: 1px solid var(--line);
    margin: 18px 0;
  }
  .plainOriginal {
    white-space: pre-wrap;
    line-height: 1.55;
  }
  .previewBody {
    max-height: 70dvh;
    overflow: auto;
    overscroll-behavior: contain;
    overflow-wrap: anywhere;
    white-space: pre-wrap;
    line-height: 1.55;
  }
  .previewBody .rich {
    white-space: normal;
  }
  .plainOriginal :global(a),
  .previewBody :global(a) {
    display: inline;
    padding: 0;
    color: #166597;
    text-decoration: underline;
  }
  .avatar {
    position: relative;
  }
  .avatar img {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
    border-radius: inherit;
  }
</style>
