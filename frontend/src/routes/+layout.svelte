<script lang="ts">
  import '../lib/app.css'
  import '../lib/local.css'
  let { children } = $props()
</script>

<svelte:head><title>o3link</title></svelte:head>
<svelte:window
  onunhandledrejection={(e) => {
    if (e.reason instanceof Error) alert(e.reason.message)
  }}
/>
{@render children()}
