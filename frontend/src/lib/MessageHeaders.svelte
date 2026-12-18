<script lang="ts">
  import type { Message } from './api'
  let { message, reserveClose = false }: { message: Message; reserveClose?: boolean } = $props()
</script>

<dl class="addresses" class:reserveClose>
  {#each Object.entries({ from: [message], ...message.recipients }) as [field, people]}
    {#if people.length}
      <dt>{field}</dt>
      <dd>
        {#each people as person}
          {@const added =
            (field === 'to' || field === 'cc') &&
            message.added_recipients?.some((p) => p.email === person.email)}
          <div class:added>
            {#if person.name && person.name !== person.email}<bdi>{person.name}</bdi>{/if}
            <bdi dir="ltr">{person.email}</bdi>
            {#if added}<span class="newLabel">Added</span>{/if}
          </div>
        {/each}
      </dd>
    {/if}
  {/each}
  <dt>Date</dt>
  <dd>{new Date(message.at).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })}</dd>
</dl>

<style>
  .addresses.reserveClose dd:first-of-type {
    padding-right: 28px;
  }
  .addresses {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr);
    gap: 12px 16px;
    margin: 4px;
    font-size: 14px;
    line-height: 1.45;
    user-select: text;
  }
  dt {
    color: var(--mut);
    text-transform: capitalize;
  }
  dd {
    margin: 0;
    overflow-wrap: anywhere;
  }
  .addresses dd div {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    column-gap: 8px;
  }
  dd div + div {
    margin-top: 6px;
  }
  .added {
    color: var(--green);
  }
  .newLabel {
    background: #e2f3ed;
    padding: 1px 5px;
    border-radius: 4px;
    font-size: 11px;
    font-weight: 600;
  }
  bdi:has(+ bdi) {
    font-weight: 600;
  }
  bdi + bdi {
    color: var(--mut);
    font-size: 13px;
  }
  bdi {
    min-width: 0;
  }
</style>
