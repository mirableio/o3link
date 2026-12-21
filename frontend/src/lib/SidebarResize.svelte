<script lang="ts">
  import { innerWidth } from 'svelte/reactivity/window'

  const storageKey = 'o3link.sidebarWidth'
  const min = 198
  const max = $derived(Math.min(420, (innerWidth.current ?? 1060) - 660))
  let preferred = $state<number | null>(null)
  let drag = $state<{ x: number; width: number; previous: number | null }>()
  const width = $derived(
    Math.max(min, Math.min(max, preferred ?? ((innerWidth.current ?? 1060) <= 1060 ? 198 : 236))),
  )

  try {
    const saved = Number(localStorage.getItem(storageKey))
    if (saved >= min && saved <= 420) preferred = saved
  } catch {
    // Storage can be blocked in private browsing.
  }

  $effect(() => {
    if (preferred === null) return
    document.body.style.setProperty('--side', width + 'px')
    return () => document.body.style.removeProperty('--side')
  })

  function save() {
    try {
      if (preferred === null) localStorage.removeItem(storageKey)
      else localStorage.setItem(storageKey, String(preferred))
    } catch {
      // Resizing still works for this view.
    }
  }

  function reset() {
    preferred = null
    save()
  }
</script>

<!-- A focusable ARIA separator is an interactive window splitter. -->
<!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
<div
  role="separator"
  aria-label="Sidebar width"
  aria-orientation="vertical"
  aria-valuemin={min}
  aria-valuemax={max}
  aria-valuenow={width}
  aria-valuetext={width + ' pixels'}
  tabindex="0"
  title="Drag to resize · Double-click to reset"
  class:dragging={drag}
  onpointerdown={(e) => {
    if (!e.isPrimary || e.button !== 0) return
    e.currentTarget.setPointerCapture(e.pointerId)
    drag = { x: e.clientX, width, previous: preferred }
  }}
  onpointermove={(e) => {
    if (drag && e.isPrimary)
      preferred = Math.max(min, Math.min(max, drag.width + Math.round(e.clientX - drag.x)))
  }}
  onpointerup={(e) => {
    if (!drag || !e.isPrimary) return
    drag = undefined
    save()
  }}
  onlostpointercapture={() => {
    if (drag) preferred = drag.previous
    drag = undefined
  }}
  ondblclick={reset}
  onkeydown={(e) => {
    if (!['ArrowLeft', 'ArrowRight', 'Enter', 'Home', 'End'].includes(e.key)) return
    e.preventDefault()
    e.stopPropagation()
    if (e.key === 'Enter') return reset()
    if (e.key === 'Home') preferred = min
    else if (e.key === 'End') preferred = max
    else preferred = Math.max(min, Math.min(max, width + (e.key === 'ArrowRight' ? 10 : -10)))
    save()
  }}
></div>

<style>
  div {
    position: relative;
    z-index: 5;
    flex: 0 0 8px;
    margin: 0 -4px;
    cursor: col-resize;
    touch-action: none;
    user-select: none;
    outline: none;
  }
  div:is(:hover, :focus-visible, .dragging)::after {
    content: '';
    position: absolute;
    inset: 0 3px 0 2px;
    background: var(--green);
    opacity: 0.55;
  }
</style>
