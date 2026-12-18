<script lang="ts">
  import type { Row } from './api'

  let { row }: { row: Row } = $props()
  let available = $state(0)
  let required = $state(0)
  let unread = $derived(row.unread_senders ?? [])
  let names = $derived.by(() => {
    const people = row.participants.map((name, i) => ({
      name,
      label: row.participants.length === 1 ? name : name.split(' ')[0],
      unread: unread.includes(row.sender_addresses[i]),
    }))
    // Preserve first appearance for everyone except the most recent sender.
    const last = row.sender_addresses.findIndex((address) => address === row.last_sender)
    if (last >= 0 && last < people.length - 1) people.push(...people.splice(last, 1))
    return people
  })
  let compact = $derived(names.length > 2 && required > available)
  // Keep an unread author visible alongside the latest sender when space is tight.
  let first = $derived(compact ? (names.slice(0, -1).find((person) => person.unread) ?? names[0]) : names[0])
  let last = $derived(names[names.length - 1])
</script>

{#snippet full()}
  {#each names as person, i}{i ? ', ' : ''}<bdi class:unreadSender={person.unread}>{person.label}</bdi>{/each}
{/snippet}

<div class="people" title={names.map((person) => person.name).join(', ')} bind:clientWidth={available}>
  {#if names.length > 2}
    <span class="measure" aria-hidden="true" bind:offsetWidth={required}>
      <span>{@render full()}</span><small>{row.message_count}</small>
    </span>
  {/if}
  {#if compact || names.length === 2}
    <span class="senderNames">
      <bdi class="cut" class:unreadSender={first.unread}>{first.label}</bdi>
      {#if compact}<span class="omitted">…</span>{:else}<span class="comma">,</span>{/if}
      <bdi class="cut" class:unreadSender={last.unread}>{last.label}</bdi>
    </span>
  {:else}
    <span class="cut">{@render full()}</span>
  {/if}
  {#if row.message_count > 1}<small>{row.message_count}</small>{/if}
</div>

<style>
  .people {
    position: relative;
    overflow: hidden;
  }
  .measure {
    position: absolute;
    display: flex;
    gap: inherit;
    width: max-content;
    white-space: nowrap;
    visibility: hidden;
  }
  .senderNames {
    display: flex;
    min-width: 0;
    gap: 3px;
  }
  .senderNames bdi:not(.unreadSender) {
    flex-shrink: 2;
  }
  .comma {
    margin-left: -3px;
  }
  .omitted {
    color: var(--mut);
  }
</style>
