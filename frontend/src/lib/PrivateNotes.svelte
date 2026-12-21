<script lang="ts">
  import { NotebookPen } from '@lucide/svelte'
  let {
    notesBox = $bindable(),
    notes,
    noteStatus,
    draft,
    queue,
  }: {
    notesBox?: HTMLTextAreaElement
    notes: string
    noteStatus: string
    draft: (s: string) => void
    queue: () => void
  } = $props()
</script>

<div class="pad">
  <div class="flex">
    <b><NotebookPen />Private notes</b><button
      class="right mini"
      disabled={noteStatus !== 'Retry save'}
      onclick={queue}
    >
      {noteStatus}
    </button>
  </div>
  <textarea
    bind:this={notesBox}
    rows="4"
    value={notes}
    placeholder="Add a note…"
    oninput={(e) => draft(e.currentTarget.value)}
    onblur={() => {
      if (noteStatus === 'Editing') queue()
    }}></textarea>
</div>
