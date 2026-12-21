<script lang="ts">
  import { Mail, MessageCircle } from '@lucide/svelte'
  let { whatsapp = false, project = '' }: { whatsapp?: boolean; project?: string } = $props()
  const suffix = $derived(project && project !== 'all' ? '?project=' + encodeURIComponent(project) : '')
</script>

<div class="sources">
  <a aria-label="Mail" title="Mail" aria-current={!whatsapp ? 'page' : undefined} href={'/mail' + suffix}>
    <Mail /><span>Mail</span>
  </a>
  <a
    aria-label="WhatsApp"
    title="WhatsApp"
    aria-current={whatsapp ? 'page' : undefined}
    href={'/whatsapp' + suffix}
  >
    <MessageCircle /><span>WhatsApp</span>
  </a>
</div>

<style>
  .sources {
    display: flex;
    flex: none;
    margin: 0 12px 0 4px;
    border: 1px solid #d4d8d7;
    padding: 2px;
    border-radius: 9px;
    background: #e2e5e4;
  }
  .sources a {
    color: #535e5a;
    font-size: 13px;
    padding: 6px 10px;
    gap: 6px;
  }
  .sources a[aria-current] {
    background: white;
    color: var(--green);
    box-shadow: 0 1px 3px #0002;
  }
  .sources :global(svg) {
    width: 16px;
    height: 16px;
  }
  @media (max-width: 1170px) {
    .sources span {
      display: none;
    }
    .sources a {
      padding: 6px 8px;
    }
  }
  @media (max-width: 680px) {
    .sources {
      margin-inline: 2px;
    }
    .sources a {
      padding: 5px;
    }
  }
  :global(.topbar.searching) .sources {
    display: none;
  }
</style>
