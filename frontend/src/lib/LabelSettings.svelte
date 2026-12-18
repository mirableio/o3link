<script lang="ts">
  import { untrack } from 'svelte'
  import { api, type MailLabels } from './api'
  import { labelOptions } from './labels'
  let { account, prefs }: { account: string; prefs: MailLabels } = $props()
  let visibility = $state(untrack(() => prefs.visibility))
  let query = $state(''),
    saving = $state(false),
    error = $state(''),
    saved = $state(false)
  let options = $derived(labelOptions({ ...prefs, visibility }))
  let groups = $derived([
    { name: 'Mailbox', items: options.filter((l) => l.initial && !l.custom) },
    { name: 'Your labels', items: options.filter((l) => l.custom) },
    { name: 'Other Gmail labels', items: options.filter((l) => !l.initial) },
  ])
  let count = $derived(options.filter((l) => l.visible).length)
  async function store(next: Record<string, boolean>) {
    const previous = visibility
    saving = true
    saved = false
    error = ''
    visibility = next
    try {
      await api('settings', { ['label_visibility:' + account]: next })
      saved = true
    } catch (e) {
      visibility = previous
      error = (e as Error).message
    } finally {
      saving = false
    }
  }
  function toggle(id: string, checked: boolean, initial: boolean) {
    const next = { ...visibility }
    if (checked === initial) delete next[id]
    else next[id] = checked
    void store(next)
  }
</script>

<details class="maintenance labels">
  <summary>Conversation labels <span>{count} shown</span></summary>
  <p>
    Choose which Gmail labels appear in the mail list and beside the conversation title. Inbox is omitted in
    the Inbox list.
  </p>
  <div class="tools">
    <input type="search" placeholder="Find a label" aria-label="Find a label" bind:value={query} />
    <button
      disabled={saving || !count}
      onclick={() => store(Object.fromEntries(options.filter((l) => l.initial).map((l) => [l.id, false])))}
    >
      Hide all
    </button>
    <button disabled={saving || !Object.keys(visibility).length} onclick={() => store({})}>
      Restore defaults
    </button>
  </div>
  <div class="options">
    {#each groups as group}
      {@const matches = group.items.filter((l) => l.name.toLowerCase().includes(query.trim().toLowerCase()))}
      {#if matches.length}
        <fieldset>
          <legend>{group.name}</legend>
          {#each matches as label (label.id)}
            <label>
              <input
                type="checkbox"
                disabled={saving}
                checked={label.visible}
                onchange={(e) => toggle(label.id, e.currentTarget.checked, label.initial)}
              /><bdi>{label.name}</bdi>
            </label>
          {/each}
        </fieldset>
      {/if}
    {/each}
  </div>
  <small aria-live="polite" class:warn={!!error}>
    {error || (saving ? 'Saving…' : saved ? 'Saved' : '')}
  </small>
</details>

<style>
  .labels {
    border-top: 1px solid var(--line);
    padding-top: 14px;
  }
  summary {
    color: #20362f;
    font-weight: 600;
  }
  summary span {
    float: right;
    font-size: 13px;
    color: var(--mut);
    font-weight: 400;
  }
  .tools {
    display: flex;
    align-items: center;
    gap: 6px;
    flex-wrap: wrap;
  }
  .tools input {
    flex: 1 1 150px;
  }
  .tools button {
    font-size: 13px;
    color: var(--green);
  }
  .options {
    max-height: 38vh;
    overflow: auto;
    margin-top: 8px;
    scrollbar-width: thin;
  }
  .options:empty:after {
    content: 'No matching labels';
  }
  fieldset {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(180px, 100%), 1fr));
    gap: 2px;
    min-width: 0;
    padding: 0;
    border: 0;
    margin: 12px 0;
  }
  legend {
    font-weight: 600;
    font-size: 12px;
    padding: 0 0 5px;
    color: var(--mut);
  }
  label {
    display: flex;
    align-items: center;
    gap: 9px;
    cursor: pointer;
    overflow-wrap: anywhere;
    padding: 6px;
    border-radius: 6px;
    color: #20362f;
  }
  label:hover {
    background: #f2f7f5;
  }
  .options label input {
    width: 16px;
    height: 16px;
    flex: none;
    margin: 0;
    accent-color: var(--green);
    cursor: pointer;
  }
  small {
    color: var(--green);
    min-height: 16px;
  }
  small.warn {
    color: #9d3418;
  }
</style>
