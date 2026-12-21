<script lang="ts">
  import { projectGroups } from './projectGroups'
  import { Check } from '@lucide/svelte'
  import type { Project } from './api'
  import { projectIcon } from './projectIcons'
  let {
    projects,
    icons,
    current,
    browse = false,
    choose,
  }: {
    projects: Project[]
    icons: { all_icon?: string; unsorted_icon?: string }
    current: string | null
    browse?: boolean
    choose: (id: string) => void
  } = $props()
  const unsorted = $derived({
    id: 'unsorted',
    name: 'Unsorted',
    slug: 'unsorted',
    icon: icons.unsorted_icon || '➕',
  })
  const choices = $derived(
    browse
      ? [{ id: '', name: 'All projects', slug: 'all', icon: icons.all_icon || '📥' }, unsorted, ...projects]
      : [...projects, unsorted],
  )
</script>

<div class="choices">
  {#each projectGroups(choices) as group (group.name)}
    {#if group.name !== 'Projects'}<div class="cap">{group.name}</div>{/if}
    {#each group.items as p (p.id)}
      {@const active = p.id === (current ?? (browse ? '' : 'unsorted'))}
      <button class:chosen={browse && active} aria-pressed={active} onclick={() => choose(p.id)}>
        {projectIcon(p)}
        {p.name}{#if !browse && active}<Check class="right" />{/if}
      </button>
    {/each}
  {/each}
</div>

<style>
  .choices .cap {
    border-top: 1px solid var(--line);
    margin: 5px 0 2px;
    padding: 9px 9px 3px;
    font-size: 11px;
    color: var(--mut);
  }
</style>
