<script module lang="ts">
  export type Command = {
    label: string
    group: string
    key?: string
    run: () => unknown
    keywords?: string
    available?: boolean
  }
</script>

<script lang="ts">
  import { tick } from 'svelte'
  import {
    Search,
    X,
    Keyboard,
    Command as CommandIcon,
    ArrowUp,
    ArrowDown,
    CornerDownLeft,
  } from '@lucide/svelte'
  let { commands, searchMail }: { commands: Command[]; searchMail: (term: string) => void } = $props()
  let dialog: HTMLDialogElement,
    input = $state<HTMLInputElement>(),
    results: HTMLDivElement
  let visible = $state(false)
  let help = $state(false),
    term = $state(''),
    index = $state(0)
  let matches = $derived.by(() => {
    const text = term.trim()
    const words = text.toLowerCase().split(/\s+/)
    const rows = commands.filter(
      (c) =>
        c.available !== false &&
        words.every((w) => (c.label + ' ' + c.group + ' ' + (c.keywords || '')).toLowerCase().includes(w)),
    )
    if (text)
      rows.push({ label: 'Search mail for “' + text + '”', group: 'Search', run: () => searchMail(text) })
    return rows
  })
  let shortcuts = $derived(commands.filter((c) => c.key))
  export function isOpen() {
    return dialog.open
  }
  export async function show(guide = false) {
    visible = true
    term = ''
    index = 0
    help = guide
    if (!dialog.open) dialog.showModal()
    await tick()
    if (!dialog.open) return
    if (!help) input?.focus()
    else dialog.querySelector<HTMLButtonElement>('.close')?.focus()
    results.scrollTop = 0
  }
  function execute(c: Command) {
    dialog.close()
    c.run()
  }
  function navigate(e: KeyboardEvent) {
    if (e.isComposing) return
    if (e.key === 'Enter') {
      e.preventDefault()
      if (!e.repeat && matches[index]) execute(matches[index])
    } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      index = (index + (e.key === 'ArrowDown' ? 1 : -1) + matches.length) % matches.length
      document.getElementById('command-' + index)?.scrollIntoView({ block: 'nearest' })
    }
  }
</script>

<dialog
  bind:this={dialog}
  onclose={() => (visible = dialog.open)}
  aria-label={help ? 'Keyboard shortcuts' : 'Command palette'}
  onpointerdown={(e) => {
    if (e.target === dialog) dialog.close()
  }}
>
  <div class="shell">
    <div class="top">
      {#if help}<Keyboard /><strong>Keyboard shortcuts</strong>
        <button class="switch" onclick={() => show()}><CommandIcon />Commands</button>
      {:else}
        <Search /><input
          bind:this={input}
          bind:value={term}
          oninput={() => {
            index = 0
            results.scrollTop = 0
          }}
          onkeydown={navigate}
          placeholder="Find an action, project, track or task…"
          aria-label="Find a command"
          role="combobox"
          aria-autocomplete="list"
          aria-controls="commands"
          aria-expanded="true"
          aria-activedescendant={'command-' + index}
          autocomplete="off"
        />
        <button title="Keyboard shortcuts (?)" onclick={() => show(true)}><Keyboard /></button>
      {/if}
      <button class="close" aria-label="Close" onclick={() => dialog.close()}><X /></button>
    </div>
    <div class="results" bind:this={results}>
      {#if help}
        {#each shortcuts as c, i}
          {#if c.group !== shortcuts[i - 1]?.group}<div class="heading">{c.group}</div>{/if}
          <div class="shortcut">{c.label}<kbd>{c.key}</kbd></div>
        {/each}
        <div class="shortcut">Close panel or return to list<kbd>Esc</kbd></div>
      {:else}
        <div role="listbox" id="commands" aria-label="Commands">
          {#each visible ? matches : [] as c, i}
            {#if c.group !== matches[i - 1]?.group}<div class="heading" role="presentation">
                {c.group}
              </div>{/if}
            <button
              role="option"
              tabindex="-1"
              aria-selected={index === i}
              id={'command-' + i}
              onpointermove={() => (index = i)}
              onmousedown={(e) => e.preventDefault()}
              onclick={() => execute(c)}
            >
              <span class="cut">{c.label}</span>{#if c.key}<kbd>{c.key}</kbd>{/if}
            </button>
          {/each}
        </div>
      {/if}
    </div>
    <div class="bottom">
      {#if help}Single-key shortcuts pause while typing.{:else}<ArrowUp /><ArrowDown /> Navigate <CornerDownLeft
        /> Run{/if}<span>Esc to close</span>
    </div>
  </div>
</dialog>

<style>
  dialog {
    width: min(570px, 94vw);
    padding: 0;
    margin: min(12vh, 100px) auto auto;
    overflow: hidden;
    border: 0;
    box-shadow: 0 16px 70px #102f2740;
  }
  .shell {
    display: flex;
    flex-direction: column;
    max-height: 78dvh;
  }
  .top,
  .bottom,
  .shortcut,
  .results button {
    display: flex;
    align-items: center;
    gap: 9px;
  }
  .top {
    padding: 10px 14px 10px 20px;
    border-bottom: 1px solid var(--line);
    color: #53615d;
    gap: 5px;
  }
  .top strong {
    font-size: 16px;
    margin-left: 6px;
    color: #192b24;
  }
  .switch {
    margin-left: auto;
    font-size: 13px;
  }
  .top input {
    border: none;
    outline: 0;
    flex: 1;
    min-width: 0;
    margin: 0;
    padding: 8px;
    font-size: 16px;
  }
  .results {
    overflow: auto;
    padding: 6px 9px 12px;
    scrollbar-width: thin;
  }
  .heading {
    padding: 13px 11px 5px;
    color: var(--mut);
    font-size: 11px;
    letter-spacing: 1px;
    text-transform: uppercase;
    font-weight: 650;
  }
  .results button,
  .shortcut {
    width: 100%;
    padding: 9px 11px;
    justify-content: start;
    font-size: 15px;
    text-align: left;
    min-height: 38px;
  }
  .shortcut {
    min-height: 32px;
    padding-block: 4px;
  }
  .results button[aria-selected='true'] {
    color: var(--green);
    background: #e3f3ed;
  }
  kbd {
    margin-left: auto;
    font-size: 12px;
    white-space: nowrap;
  }
  .bottom {
    background: #f8faf9;
    color: #576560;
    padding: 11px 18px;
    font-size: 12px;
    border-top: 1px solid var(--line);
    gap: 4px;
  }
  .bottom :global(svg) {
    width: 14px;
    height: 14px;
  }
  .bottom :global(svg:nth-child(3)) {
    margin-left: 14px;
  }
  .bottom span {
    margin-left: auto;
  }
</style>
