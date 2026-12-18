<script lang="ts">
  import { Image as ImageIcon } from '@lucide/svelte'
  import type { RichNode } from './api'
  let {
    nodes,
    subject,
    automatic,
    github = false,
  }: { github?: boolean; nodes: RichNode[]; subject: string; automatic: boolean } = $props()
  let requested = $state(false)
  let images = $derived(automatic || requested)
  function hasImages(parts: RichNode[]): boolean {
    return parts.some(
      (n) =>
        typeof n !== 'string' &&
        ((n.tag === 'img' && n.src?.startsWith('https://')) || hasImages(n.children)),
    )
  }
  const illustrated = $derived(hasImages(nodes))
  function repeatedTitle(node: Exclude<RichNode, string>) {
    return (
      /^h[1-6]$/.test(node.tag) &&
      node.children.every((c) => typeof c === 'string') &&
      node.children.join('').trim() === subject.trim()
    )
  }
  const tags = new Set(
    'p span div strong b em i u s del code pre blockquote table thead tbody tfoot caption tr th td ul ol li h1 h2 h3 h4 h5 h6 small sub sup bdi'.split(
      ' ',
    ),
  )
</script>

{#snippet render(parts: RichNode[])}
  {#each parts as n}
    {#if typeof n === 'string'}{n}
    {:else if n.tag === 'img'}
      {#if n.src?.startsWith('/api/inline/') || (images && n.src?.startsWith('https://'))}<img
          src={n.src}
          alt={n.alt || ''}
          width={n.width || undefined}
          referrerpolicy="no-referrer"
          loading="lazy"
        />{/if}
    {:else if n.tag === 'br'}<br />
    {:else if n.tag === 'hr'}<hr />
    {:else if n.tag === 'a' && n.href && /^(https?:\/\/|mailto:)/i.test(n.href)}
      <a href={n.href} title={n.href} target="_blank" rel="noopener noreferrer">
        {@render render(n.children)}
      </a>
    {:else if n.center && n.tag === 'div'}
      <div class:centered={images} dir={n.dir}>{@render render(n.children)}</div>
    {:else if github && n.tag === 'pre' && n.children.every((c) => typeof c === 'string') && n.children
        .join('')
        .startsWith('> ')}
      <div class="reviewDiff">
        {#each n.children.join('').trimEnd().split(/\r?\n/) as raw}
          {@const line = raw.replace(/^> /, '')}
          <div class:add={line.startsWith('+')} class:del={line.startsWith('-')}>{line || ' '}</div>
        {/each}
      </div>
    {:else if github && n.tag === 'task'}
      <li class="task">{@render render(n.children)}</li>
    {:else if tags.has(n.tag)}
      <svelte:element
        this={n.tag}
        hidden={!images && illustrated && repeatedTitle(n)}
        dir={n.dir}
        {...{ colspan: n.colspan, rowspan: n.rowspan }}
      >
        {@render render(n.children)}
      </svelte:element>
    {:else}{@render render(n.children)}{/if}
  {/each}
{/snippet}
{#if !images && illustrated}
  <button
    class="imageToggle"
    title="Loading external images may tell the sender you opened this message"
    onclick={() => (requested = true)}
  >
    <ImageIcon />Show images
  </button>
{/if}
{@render render(nodes)}

<style>
  li.task {
    list-style: none;
    text-indent: -1.4em;
  }
  .reviewDiff {
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    font:
      13px/1.6 ui-monospace,
      monospace;
    background: #f4f6f7;
    border-radius: 6px;
    overflow: hidden;
    margin: 8px 0 12px;
  }
  .reviewDiff div {
    padding-inline: 10px;
  }

  .imageToggle {
    display: flex;
    font-size: 13px;
    line-height: 1.3;
    color: var(--green);
    padding: 5px 9px;
    background: #f1f6f4;
    margin: 0 0 14px;
  }
  .centered {
    text-align: center;
  }
  img {
    max-width: 100%;
    height: auto;
    vertical-align: middle;
  }
  .centered :global(h3) {
    font-size: 1.45em;
    font-weight: 550;
    margin: 1.1em 0;
  }
</style>
