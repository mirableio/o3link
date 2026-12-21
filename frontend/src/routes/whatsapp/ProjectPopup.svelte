<script lang="ts">
  import { X } from '@lucide/svelte'
  import ProjectChoices from '../../lib/ProjectChoices.svelte'
  import type { Index } from './data'
  let {
    data,
    current,
    browse = false,
    choose,
  }: {
    data: Index
    current: string | null
    browse?: boolean
    choose: (id: string) => void
  } = $props()
  const label = $derived(browse ? 'Browse projects' : 'Project')
  let panel: HTMLDivElement
  export function show(trigger: HTMLButtonElement) {
    const rect = trigger.getBoundingClientRect()
    panel.showPopover({ source: trigger })
    panel.style.left = Math.max(8, Math.min(rect.left, innerWidth - panel.offsetWidth - 10)) + 'px'
    panel.style.top = Math.max(8, Math.min(rect.bottom + 3, innerHeight - panel.offsetHeight - 10)) + 'px'
    panel.querySelector<HTMLButtonElement>('[aria-pressed=true]')?.focus()
  }
</script>

<div bind:this={panel} class="popup" popover="auto" role="dialog" aria-label={label}>
  <div class="flex">
    <b>{label}</b><button class="right" aria-label="Close" onclick={() => panel.hidePopover()}><X /></button>
  </div>
  <ProjectChoices
    projects={data.projects}
    icons={data.icons}
    {current}
    {browse}
    choose={(id) => {
      panel.hidePopover()
      if (id !== (current ?? 'unsorted')) choose(id)
    }}
  />
</div>

<style>
  .popup {
    inset: auto;
    margin: 0;
    color: inherit;
  }
</style>
