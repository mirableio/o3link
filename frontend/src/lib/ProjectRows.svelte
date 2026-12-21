<script lang="ts">
  import ProjectIcon from './ProjectIcon.svelte'
  import { projectGroups } from './projectGroups'
  import { GripVertical, Plus, X } from '@lucide/svelte'
  import { api, type Project } from './api'
  type Item = Pick<Project, 'name' | 'id' | 'slug' | 'icon' | 'category'>
  let {
    projects,
    current,
    counts,
    unread,
    select,
    changeIcon,
    created,
    reordered,
  }: {
    projects: Item[]
    current: string
    counts: Record<string, number>
    unread?: Record<string, { total: number; muted: number }>
    select: (id: string) => void
    changeIcon: (id: string, icon: string) => void | Promise<void>
    reordered: () => Promise<void>
    created: (p: Project) => Promise<void>
  } = $props()
  let dialog: HTMLDialogElement,
    name = $state(''),
    category = $state('Work'),
    busy = $state(false),
    error = $state('')
  let dragging = $state(''),
    target = $state(''),
    saving = $state(false),
    orderError = $state('')
  function clearDrag() {
    dragging = target = ''
  }
  async function move(group: string, items: Item[], from: number, to: number) {
    clearDrag()
    if (saving || from < 0 || from === to || to < 0 || to >= items.length) return
    const ids = items.map((p) => p.id)
    ids.splice(to, 0, ...ids.splice(from, 1))
    saving = true
    orderError = ''
    try {
      await api('projects/order?category=' + encodeURIComponent(group), ids)
      await reordered()
    } catch (e) {
      orderError = (e as Error).message
    } finally {
      saving = false
    }
  }
  async function add(e: SubmitEvent) {
    e.preventDefault()
    if (!name.trim() || busy) return
    busy = true
    error = ''
    try {
      const project = await api<Project>('projects', {
        name: name.trim(),
        category,
        color: '#197662',
        icon: '📁',
      })
      name = ''
      dialog.close()
      await created(project)
    } catch (e) {
      error = (e as Error).message
      if (!dialog.open) dialog.showModal()
    } finally {
      busy = false
    }
  }
</script>

{#each projectGroups(projects) as group (group.name)}
  {@const sortable = group.name !== 'Projects' && group.items.length > 1}
  {@const from = group.items.findIndex((p) => p.id === dragging)}
  <div class="cap" class:trackHeading={group.name !== 'Projects'}>{group.name}</div>
  {#each group.items as p, i (p.id)}
    {@const id = p.id || 'all'}
    {@const count = counts[id] ?? 0}
    {@const pending = unread?.[id]?.total ?? 0}
    {@const muted = unread?.[id]?.muted ?? 0}
    {@const hint =
      `${pending} unread ${pending === 1 ? 'chat' : 'chats'}` + (muted ? ` · ${muted} muted` : '')}
    <div
      class="sideRow"
      class:active={p.id === current}
      class:dragged={sortable && dragging === p.id}
      class:before={sortable && target === p.id && from > i}
      class:after={sortable && target === p.id && from >= 0 && from < i}
    >
      <ProjectIcon project={p} choose={(icon) => changeIcon(p.id, icon)} />
      <button
        draggable={sortable && !saving}
        aria-keyshortcuts={sortable ? 'Alt+ArrowUp Alt+ArrowDown' : undefined}
        title={sortable ? 'Drag to reorder or use Alt + ↑ / ↓' : undefined}
        ondragstart={(e) => {
          if (!sortable || saving || !e.dataTransfer) return e.preventDefault()
          dragging = p.id
          e.dataTransfer.effectAllowed = 'move'
          e.dataTransfer.setData('text/plain', p.name)
        }}
        ondragover={(e) => {
          if (from < 0 || !sortable) return
          e.preventDefault()
          target = p.id
        }}
        ondragleave={() => {
          if (target === p.id) target = ''
        }}
        ondragend={clearDrag}
        ondrop={(e) => {
          if (from < 0 || !sortable) return
          e.preventDefault()
          void move(group.name, group.items, from, i)
        }}
        onkeydown={(e) => {
          if (!sortable || !e.altKey || !['ArrowUp', 'ArrowDown'].includes(e.key)) return
          e.preventDefault()
          void move(group.name, group.items, i, i + (e.key === 'ArrowUp' ? -1 : 1))
        }}
        onclick={() => select(p.id)}
        aria-label={pending ? `${p.name}, ${count} total, ${hint}` : undefined}
      >
        <span class="cut">{p.name}</span>
        {#if sortable}<span class="grip"><GripVertical size={14} /></span>{/if}
        <small
          class:zero={!count}
          class:unread={pending > 0}
          class:mutedOnly={pending > 0 && pending === muted}
        >
          {count}
          {#if pending}
            <span role="tooltip">{hint}</span>
          {/if}
        </small>
      </button>
    </div>
  {/each}
{/each}
{#if orderError}<p role="alert">{orderError}</p>{/if}
<div class="newProject">
  <button
    onclick={() => {
      error = ''
      category = projects.find((p) => p.id === current)?.category || 'Work'
      dialog.showModal()
    }}
  >
    <Plus />New project
  </button>
</div>
<dialog bind:this={dialog} aria-label="New project">
  <form onsubmit={add}>
    <div class="flex">
      <b>New project</b><button type="button" class="right" aria-label="Close" onclick={() => dialog.close()}>
        <X />
      </button>
    </div>
    <input required placeholder="Project name" aria-label="Project name" bind:value={name} />
    <select aria-label="Group" bind:value={category}><option>Work</option><option>Personal</option></select>
    {#if error}<p role="alert">{error}</p>{/if}
    <button class="primary" disabled={busy || !name.trim()}>Create project</button>
  </form>
</dialog>

<style>
  .sideRow {
    position: relative;
  }
  .grip {
    position: absolute;
    inset: 0 auto 0 -14px;
    width: 18px;
    display: grid;
    place-items: center;
    opacity: 0;
    color: var(--mut);
    cursor: grab;
  }
  .sideRow:is(:hover, :focus-within) .grip {
    opacity: 1;
  }
  @media (980px < width <= 1060px) {
    .grip {
      left: -6px;
      width: 12px;
    }
    .grip :global(svg) {
      width: 14px;
      justify-self: center;
    }
  }
  .sideRow.dragged {
    opacity: 0.5;
  }
  .sideRow.before {
    box-shadow: 0 -2px var(--green);
  }
  .sideRow.after {
    box-shadow: 0 2px var(--green);
  }

  .sideRow small.unread {
    position: relative;
    flex: none;
    display: inline-flex;
    align-items: center;
    gap: 5px;
    opacity: 1;
  }
  .unread::before {
    content: '';
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: #369379;
  }
  .unread.mutedOnly::before {
    background: #929b9a;
  }
  .unread [role='tooltip'] {
    visibility: hidden;
    position: absolute;
    z-index: 2;
    top: calc(100% + 4px);
    right: -6px;
    width: max-content;
    max-width: 166px;
    background: #233430;
    color: white;
    border-radius: 7px;
    padding: 6px 9px;
    font-size: 12px;
    font-weight: 500;
    text-align: left;
    pointer-events: none;
  }
  .unread:hover [role='tooltip'],
  button:focus-visible .unread [role='tooltip'] {
    visibility: visible;
    transition: visibility 0s 180ms;
  }
  .newProject {
    margin-top: 10px;
    padding-top: 6px;
    border-top: 1px solid var(--line);
  }
  .newProject button {
    width: 100%;
    color: var(--mut);
    font-size: 13px;
  }
  .cap.trackHeading {
    height: 38px;
    line-height: 38px;
    margin-top: 10px;
  }
  dialog {
    border: 1px solid var(--line);
    border-radius: 13px;
    padding: 15px;
    color: inherit;
    width: min(340px, 92vw);
  }
  form {
    display: grid;
    gap: 12px;
  }
  form input,
  form select {
    width: 100%;
    padding: 9px;
    border: 1px solid var(--line);
    border-radius: 7px;
    background: white;
  }
</style>
