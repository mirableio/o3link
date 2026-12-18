<script lang="ts">
  import { Image as ImageIcon } from '@lucide/svelte'

  let { html, automatic, zoom }: { html: string; automatic: boolean; zoom: number } = $props()
  let requested = $state(false)
  const images = $derived(automatic || requested)
  const illustrated = $derived(/<img\b[^>]*\bsrc="https:|\bbackground\s*=|url\s*\(/i.test(html))
  // The parent needs read access for sizing. Never enable scripts in this frame.
  // Apply the image policy before parsing any sender HTML, including CSS URLs.
  const srcdoc = $derived(`<!doctype html>
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'unsafe-inline'; img-src ${location.origin}/api/inline/ ${images ? 'https:' : ''}">
    <meta name="referrer" content="no-referrer">
    <style>
      body { margin:0; display:flow-root; font:14px Arial,sans-serif; overflow-wrap:anywhere }
      table { max-width:100% }
      /* Honor cell alignment over blanket TD/P rules. Sender classes and inline styles still win. */
      :where(td, th)[align="center" i] { text-align:center }
      :where(td, th)[align="left" i] { text-align:left }
      :where(td, th)[align="right" i] { text-align:right }
      :where(td, th):is([align="center" i], [align="left" i], [align="right" i]) > :where(p:not([align])) { text-align:inherit }
      /* Percentage caps collapse images in auto-sized table cells. */
      img { max-width:100vw }
      ${images ? '' : 'img:not([src^="/api/inline/"]) {display:none!important}'}
    </style>
    ${html}`)

  // The iframe load event waits for every remote image. Start sizing once
  // the srcdoc has been parsed so the reader can scroll while images load.
  function sizeFrame(frame: HTMLIFrameElement) {
    let cleanup: (() => void) | undefined
    function start() {
      if (cleanup) return
      cancelAnimationFrame(pending)
      const doc = frame.contentDocument
      if (doc?.URL === 'about:srcdoc' && doc.readyState !== 'loading') {
        cleanup = measure(frame)
      } else {
        pending = requestAnimationFrame(start)
      }
    }
    let pending = requestAnimationFrame(start)
    frame.addEventListener('load', start)
    return {
      destroy() {
        frame.removeEventListener('load', start)
        cancelAnimationFrame(pending)
        cleanup?.()
      },
    }
  }

  function measure(frame: HTMLIFrameElement) {
    const doc = frame.contentDocument
    const pane = frame.parentElement
    if (!doc?.body || !pane) return
    const body = doc.body
    const overrides = doc.createElement('style')
    doc.head.append(overrides)
    const fixedWidths = new Map<HTMLElement, string>()
    let lastWidth = 0
    let scale = 1

    function fit(width: number) {
      if (!doc) return
      // Reset only our adjustments when switching panes or resizing.
      for (const [el, value] of fixedWidths) el.style.setProperty('width', value, 'important')
      fixedWidths.clear()
      overrides.textContent = ''
      body.querySelectorAll('[data-fit]').forEach((el) => el.removeAttribute('data-fit'))
      body.style.zoom = ''
      scale = 1
      // Let desktop media queries see the app viewport while keeping the
      // message itself inside the pane. Narrow panes keep mobile styles.
      frame.style.width = width >= 640 && /@media/i.test(html) ? 'max(100%, 100vw)' : '100%'
      doc.documentElement.style.width = width + 'px'
      if (body.scrollWidth <= width + 1) return
      frame.style.width = '100%'
      if (body.scrollWidth <= width + 1) return

      // Fit fixed wrappers outside-in so nested columns keep their proportions.
      overrides.textContent =
        'table,td,div{min-width:0!important} table{max-width:100%!important} [data-fit]{width:100%!important}'
      for (const el of body.querySelectorAll<HTMLElement>('table,td,div')) {
        if (el.offsetWidth <= width) continue
        el.setAttribute('data-fit', '')
        if (el.style.getPropertyPriority('width') === 'important') {
          fixedWidths.set(el, el.style.width)
          el.style.setProperty('width', '100%', 'important')
        }
      }
      // A fixed-width cell, its padding and unbreakable text can still
      // force an entire table wider than the reading pane.
      if (body.scrollWidth > width + 1) {
        overrides.textContent += `
          [data-fit] { box-sizing:border-box; max-width:100%!important; white-space:normal!important }
          table[data-fit] span:empty:is([style*="height:1px"],[style*="height: 1px"]) { width:auto!important }
        `
      }
      const ratio = width / body.scrollWidth
      if (ratio >= 0.85 && ratio < 1) {
        scale = ratio
        body.style.zoom = String(scale)
      }
    }
    const resize = () => {
      const width = pane.clientWidth
      if (!width) return
      if (width !== lastWidth) {
        lastWidth = width
        fit(width)
      }
      const height = Math.ceil(Math.max(body.getBoundingClientRect().height, body.scrollHeight * scale))
      // Fractional zoom can leave a scrollable pixel inside the frame.
      // Let native gestures reach the parent unless the safety cap clips content.
      doc.documentElement.style.overflowY = height > 100000 ? 'auto' : 'hidden'
      frame.style.height = Math.max(1, Math.min(height, 100000)) + 'px'
    }
    const observer = new ResizeObserver(resize)
    // Image loads can change scrollable overflow without resizing the body.
    // Recheck width as well as height once intrinsic image sizes are known.
    let pending = 0
    const refit = (event: Event) => {
      if ((event.target as Element)?.tagName !== 'IMG' || pending) return
      pending = window.setTimeout(() => {
        pending = 0
        lastWidth = 0
        resize()
      }, 50)
    }
    doc.addEventListener('load', refit, true)
    doc.addEventListener('error', refit, true)
    observer.observe(pane)
    observer.observe(body)
    resize()
    return () => {
      clearTimeout(pending)
      observer.disconnect()
      doc.removeEventListener('load', refit, true)
      doc.removeEventListener('error', refit, true)
    }
  }
</script>

{#if illustrated && !images}
  <button
    title="Loading external images may tell the sender you opened this message"
    onclick={() => (requested = true)}
  >
    <ImageIcon />Show images
  </button>
{/if}
<!-- Zoom the pane so fit() measures the available width in scaled CSS pixels. -->
<div class="pane" style:zoom={zoom / 100}>
  {#key srcdoc}
    <iframe
      title="Original layout"
      sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox"
      referrerpolicy="no-referrer"
      {srcdoc}
      use:sizeFrame
    ></iframe>
  {/key}
</div>

<style>
  .pane {
    overflow: clip;
  }
  iframe {
    display: block;
    width: 100%;
    border: 0;
    height: 180px;
  }
  button {
    display: flex;
    font-size: 13px;
    padding: 5px 9px;
    color: var(--green);
    background: #f1f6f4;
    margin-bottom: 14px;
  }
</style>
