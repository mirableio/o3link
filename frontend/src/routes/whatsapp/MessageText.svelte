<script lang="ts">
  import { ExternalLink } from '@lucide/svelte'
  import type { Message } from './data'
  let { m }: { m: Message } = $props()

  // The message is authoritative. Never navigate to a URL supplied only by preview metadata.
  function webLink(text: string) {
    if (!/^https?:\/\//i.test(text)) return
    try {
      const url = new URL(text)
      if (!url.username && !url.password) return url
    } catch {
      // Leave malformed links as text.
    }
  }
  const card = $derived(m.link_preview)
  const parts = $derived(
    (m.mention_parts ?? [m.text]).flatMap((part, i) => {
      if (i % 2) return [{ text: part, mention: true, url: undefined }]
      return part
        .split(/(https?:\/\/[^\s<>"\u200e\u200f]+)/gi)
        .filter(Boolean)
        .map((text) => ({ text, mention: false, url: webLink(text) }))
    }),
  )
  const link = $derived(card && parts.find((p) => p.url && p.text === card.url)?.url)
</script>

{#if card && link}
  <a class="card" href={link.href} target="_blank" rel="noopener noreferrer" title={link.href}>
    {#if card.jpeg}
      <img
        loading="lazy"
        src={'data:image/jpeg;base64,' + card.jpeg}
        alt=""
        width={card.width}
        height={card.height}
        onerror={(e) => e.currentTarget.setAttribute('hidden', '')}
      />
    {/if}
    <span class="copy">
      {#if card.title}<strong dir="auto">{card.title}</strong>{/if}
      {#if card.description}<span class="description" dir="auto">{card.description}</span>{/if}
      <span class="host"><ExternalLink size={12} />{link.hostname}</span>
    </span>
  </a>
{/if}
{#if !link || m.text.trim() !== card?.url}
  <div class="text" dir="auto">
    {#each parts as part}{#if part.mention}<span class="mention">
          @<bdi>{part.text.slice(1)}</bdi>
        </span>{:else if part.url}<a
          class="url"
          dir="ltr"
          href={part.url.href}
          target="_blank"
          rel="noopener noreferrer"
        >
          {part.text}
        </a>{:else}{part.text}{/if}{/each}
  </div>
{/if}

<style>
  .text {
    font-size: 16px;
    line-height: 1.5;
    white-space: pre-wrap;
    unicode-bidi: plaintext;
  }
  /* Keep emoji-only lines aligned with the surrounding RTL message. */
  .text:has(.mention) {
    unicode-bidi: isolate;
  }
  .mention {
    color: #616b67;
    font-weight: 600;
  }
  .mention bdi {
    color: var(--green);
  }

  .url {
    display: inline;
    padding: 0;
    color: var(--green);
    text-decoration: underline;
    text-underline-offset: 2px;
  }
  .card {
    display: flex;
    justify-content: flex-start;
    width: min(450px, 100%);
    padding: 0;
    gap: 0;
    overflow: hidden;
    background: #152e270d;
    text-align: start;
    border-radius: 9px;
  }
  .card:hover {
    background: #11675217;
  }
  .card img {
    width: 34%;
    flex: none;
    height: auto;
    object-fit: contain;
    background: #16201e;
    align-self: stretch;
  }
  .copy {
    display: grid;
    gap: 4px;
    padding: 10px 12px;
    min-width: 0;
    font-size: 14px;
    line-height: 1.35;
  }
  strong {
    color: #202927;
  }
  .description,
  strong {
    display: -webkit-box;
    -webkit-box-orient: vertical;
    line-clamp: 2;
    -webkit-line-clamp: 2;
    overflow: hidden;
  }
  .description {
    line-clamp: 4;
    -webkit-line-clamp: 4;
    font-size: 13px;
    font-weight: 400;
    color: #52605b;
  }
  .host {
    display: flex;
    gap: 5px;
    align-items: center;
    font-size: 12px;
    color: var(--green);
    margin-top: 3px;
  }
  .card + .text {
    margin-top: 7px;
  }
  @container (max-width: 480px) {
    .card {
      flex-direction: column;
      align-items: stretch;
    }
    .card img {
      width: 100%;
      max-height: 160px;
    }
  }
</style>
