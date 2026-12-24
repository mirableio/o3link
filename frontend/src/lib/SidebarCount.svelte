<script module lang="ts">
  export function inboxHint(count: number) {
    return `${count} unread Inbox ${count === 1 ? 'conversation' : 'conversations'}`
  }
</script>

<script lang="ts">
  let { count, hint, mutedOnly = false }: { count?: number; hint: string; mutedOnly?: boolean } = $props()
</script>

<small class:zero={count === 0} class:unread={!!hint} class:mutedOnly>
  {count ?? ''}
  {#if hint}<span role="tooltip">{hint}</span>{/if}
</small>

<style>
  small.unread {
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
  :global(.trackLink:hover) .unread [role='tooltip'],
  .unread:hover [role='tooltip'],
  :global(button:focus-visible) .unread [role='tooltip'] {
    visibility: visible;
    transition: visibility 0s 180ms;
  }
</style>
