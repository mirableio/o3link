<script lang="ts">
  import { X } from '@lucide/svelte'
  import { defaultIcon, emoji, projectIcon } from './projectIcons'
  let {
    project,
    choose,
  }: {
    project: { icon: string; slug: string; name: string }
    choose: (value: string) => void | Promise<void>
  } = $props()
  let dialog: HTMLDialogElement,
    custom = $state(''),
    picking = $state(false),
    busy = $state(false),
    error = $state('')
  const choices =
    '📥 ➕ 💫 🔒 🎓 🔋 📁 📌 🧠 💡 ⚡️ 💻 🧩 💼 ⚖️ 🏠 🛠️ 🗂️ 🚀 🧪 🌱 ☕️ 💎 🌀 🎯 🧭 🛡️ 🔑 📚 🎨 🔵 🟢 🟣 🟠 🔴 🟡'.split(
      ' ',
    )
  async function select(value: string) {
    if (busy) return
    if (!emoji(value)) {
      error = 'Enter one emoji.'
      return
    }
    busy = true
    try {
      await choose(value)
      dialog.close()
    } catch (e) {
      error = (e as Error).message
    } finally {
      busy = false
    }
  }
</script>

<button
  class="iconButton"
  type="button"
  title={'Change emoji for ' + (project.name || 'new project')}
  onclick={() => {
    custom = ''
    error = ''
    picking = true
    dialog.showModal()
  }}
>
  {projectIcon(project)}
</button>
<dialog bind:this={dialog} aria-label="Project emoji" onclose={() => (picking = false)}>
  {#if picking}
    <div class="flex">
      <strong class="cut">{project.name || 'New project'}</strong><button
        type="button"
        class="right"
        aria-label="Close"
        onclick={() => dialog.close()}
      >
        <X />
      </button>
    </div>
    <div class="grid">
      {#each choices as icon}<button
          type="button"
          aria-pressed={projectIcon(project) === icon}
          onclick={() => select(icon)}
        >
          {icon}
        </button>{/each}
    </div>
    <div class="flex">
      <input
        placeholder="Paste an emoji"
        aria-label="Custom emoji"
        bind:value={custom}
        onkeydown={(e) => {
          if (e.key === 'Enter') {
            e.preventDefault()
            void select(custom.trim())
          }
        }}
      /><button type="button" class="primary" onclick={() => select(custom.trim())}>Use</button>
    </div>
    {#if error}<div class="warn">{error}</div>{/if}
    <button type="button" onclick={() => select(defaultIcon(project.slug))}>Reset to default</button>
  {/if}
</dialog>

<style>
  button.iconButton {
    font-size: 18px;
    flex: none;
    padding: 0;
    width: 36px;
    min-height: 34px;
    justify-content: center;
  }
  dialog {
    color: #202927;
    border: 1px solid var(--line);
    width: min(340px, 94vw);
    padding: 17px;
    border-radius: 16px;
    box-shadow: 0 15px 64px #162a2530;
  }
  dialog::backdrop {
    background: #17322a38;
  }
  dialog button {
    min-height: 32px;
    margin: 0;
  }
  .grid {
    display: grid;
    grid-template-columns: repeat(6, 1fr);
    gap: 3px;
    margin: 12px 0;
  }
  .grid button {
    justify-content: center;
    font-size: 21px;
    padding: 6px 0;
  }
  button[aria-pressed='true'] {
    background: #dfeee8;
  }
  dialog input {
    border: 1px solid var(--line);
    font-size: 14px;
    padding: 10px;
    flex: 1;
    margin: 0;
    border-radius: 7px;
    min-width: 0;
  }
</style>
