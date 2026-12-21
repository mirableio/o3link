<script lang="ts">
  import { onMount } from 'svelte'
  import ProjectIcon from '../../lib/ProjectIcon.svelte'
  import LabelSettings from '../../lib/LabelSettings.svelte'
  import { page } from '$app/state'
  import { ArrowLeft, RefreshCw, Plus, Check } from '@lucide/svelte'
  import { api, type Status, type Workspace, type Project, type ImagePrefs } from '../../lib/api'
  let status = $state<Status>(),
    labels = $state<Workspace['mail_labels']>({}),
    projects = $state<Project[]>([]),
    file = $state<File>(),
    error = $state(''),
    connecting = $state(false)
  let fresh = () => ({
    slug: '',
    category: 'Work',
    name: '',
    color: '#197662',
    icon: '📁',
    gmail_query: '',
    id: '',
  })
  let added = $state(fresh())
  async function update() {
    status = await api<Status>('status')
  }
  type Desktop = { installed: boolean; enabled: boolean }
  let desktop = $state<Desktop>()
  let checking = $state(false)
  let desktopError = $state('')
  async function desktopAccess(enable?: boolean) {
    checking = true
    desktopError = ''
    try {
      desktop =
        enable === undefined
          ? await api<Desktop>('whatsapp/desktop')
          : await api<Desktop>('whatsapp/desktop?enabled=' + enable, {})
    } catch (e) {
      desktopError = (e as Error).message
    } finally {
      checking = false
    }
  }
  onMount(() => {
    void desktopAccess()
    void update()
    api<Workspace>('conversations').then((x) => {
      projects = x.projects
      labels = x.mail_labels
      readOnOpen = x.settings.read_on_open
      images = x.settings.images
      trusted = images.trusted.join(', ')
    })
    const timer = setInterval(update, 3500)
    return () => clearInterval(timer)
  })
  let readOnOpen = $state<boolean>(),
    savingRead = $state(false),
    readError = $state('')
  async function saveRead(enabled: boolean) {
    savingRead = true
    readError = ''
    try {
      await api('settings', { read_on_open: enabled })
      readOnOpen = enabled
    } catch (e) {
      readError = (e as Error).message
    } finally {
      savingRead = false
    }
  }
  let images = $state<ImagePrefs>(),
    trusted = $state(''),
    savingImages = $state(false),
    imageError = $state('')
  async function saveImages(mode: ImagePrefs['mode']) {
    if (!images || savingImages) return
    const entries = [
      ...new Set(
        trusted
          .toLowerCase()
          .split(/[\s,;]+/)
          .filter(Boolean),
      ),
    ]
    if (mode === 'trusted' && entries.some((x) => !/^(?:[^@\s]+@)?[a-z0-9-]+(?:\.[a-z0-9-]+)+$/i.test(x))) {
      imageError = 'Enter email addresses or domains, such as example.com.'
      return
    }
    imageError = ''
    savingImages = true
    const next = { mode, trusted: mode === 'trusted' ? entries : images.trusted }
    try {
      await api('settings', { images: next })
      images = next
      trusted = next.trusted.join(', ')
    } catch (e) {
      imageError = (e as Error).message
    } finally {
      savingImages = false
    }
  }
  let denied = $state(false)
  async function toggleAlerts() {
    if (!status) return
    if (
      !status.alerts &&
      (!('Notification' in window) || (await Notification.requestPermission()) !== 'granted')
    ) {
      denied = true
      return
    }
    denied = false
    await api('settings', { alerts: !status.alerts })
    await update()
  }
  async function sync(account: string, recovery = false) {
    await api('sync?' + new URLSearchParams({ account, recovery: String(recovery) }), {})
    await update()
  }
  async function connect(upgrade = '') {
    connecting = true
    try {
      const data = !upgrade && file ? JSON.parse(await file.text()) : {}
      const response = await api<{ url: string }>(
        'accounts/connect' + (upgrade ? '?upgrade=' + encodeURIComponent(upgrade) : ''),
        data,
      )
      location.href = response.url
    } catch (e) {
      error = (e as Error).message
      connecting = false
    }
  }
  let photoError = $state('')
  async function photos(aid: string, action: 'connect' | 'sync' | 'disconnect') {
    connecting = true
    photoError = ''
    try {
      const res = await api<{ url: string } | null>('accounts/' + aid + '/photos/' + action, {})
      if (res?.url) location.href = res.url
      else await update()
    } catch (e) {
      photoError = (e as Error).message
    } finally {
      connecting = false
    }
  }
  async function save(p: Project) {
    const result = await api<Project>('projects', p)
    if (!p.id) {
      projects.push(result)
      added = fresh()
    } else projects = projects.map((x) => (x.id === p.id ? result : x))
    await api('sync', {})
  }
</script>

<div class="setup">
  <a class="flex" href="/mail"><ArrowLeft /> Back to mail</a>
  <h1>Settings</h1>
  {#if readOnOpen !== undefined}
    <h2>Reading</h2>
    <div class="box">
      <label class="flex">
        <input
          type="checkbox"
          style="width:18px;height:18px;accent-color:var(--green)"
          checked={readOnOpen}
          disabled={savingRead}
          onchange={(e) => {
            const next = e.currentTarget.checked
            e.currentTarget.checked = !next
            void saveRead(next)
          }}
        />
        <b>Mark conversations as read when opened</b>
      </label>
      <p>
        Applies to accounts with Gmail actions enabled. If you mark a conversation unread, it stays unread
        until you open it again.
      </p>
      {#if readError}<small class="warn">{readError}</small>{/if}
    </div>
  {/if}
  <h2>Gmail accounts</h2>
  {#if page.url.searchParams.has('failed')}<p class="warn">
      Google sign-in didn’t finish. Choose the matching account and grant the requested permissions. Check the
      OAuth audience and Keychain access if this persists.
    </p>{/if}
  {#if status}
    {#each status.accounts as a (a.id)}
      <div class="box">
        <div class="flex">
          <div>
            <b>{a.email}</b><small>
              {a.error ||
                (a.syncing
                  ? 'Syncing…'
                  : a.last_sync_at
                    ? 'Last sync ' + new Date(a.last_sync_at).toLocaleString()
                    : 'Waiting for first sync')}
            </small>
          </div>
          <button class="right outline" disabled={a.syncing} onclick={() => sync(a.id)}>
            <RefreshCw />Sync now
          </button>
        </div>
        <div class="flex">
          {#if a.writable}<span class="flex"><Check /> Gmail actions enabled</span>{:else}<span>
              Read-only
            </span>{/if}
          <button
            class={a.writable ? 'right outline' : 'right primary'}
            disabled={connecting}
            onclick={() => connect(a.id)}
          >
            {a.writable ? 'Reconnect' : 'Enable Gmail actions'}
          </button>
        </div>
        {#if !a.writable}<p>
            Choose this same account in Google. The permission includes sending mail. o3link only changes read
            status and Inbox membership. Check the Reading setting above for automatic read changes.
          </p>{/if}
        <div class="contactPhotos">
          <div class="flex">
            <div>
              <b>Contact photos</b>
              {#if a.photos_synced_at != null}
                <small>
                  {a.photos_syncing
                    ? 'Refreshing photos…'
                    : a.photos_error
                      ? 'Refresh failed'
                      : a.photos_synced_at
                        ? a.photo_count +
                          ' email addresses with photos · ' +
                          new Date(a.photos_synced_at).toLocaleString()
                        : 'Waiting for first refresh'}
                </small>
              {/if}
            </div>
            {#if a.photos_synced_at == null}
              <button class="right outline" disabled={connecting} onclick={() => photos(a.id, 'connect')}>
                Connect contacts
              </button>
            {:else}
              <button
                class="right outline"
                disabled={connecting || a.photos_syncing}
                onclick={() => photos(a.id, 'sync')}
              >
                <RefreshCw />Refresh
              </button>
            {/if}
          </div>
          {#if a.photos_error}<small class="warn">{a.photos_error}</small>{/if}
          {#if a.photos_synced_at == null || a.photos_error}
            <p>
              Enable the <a
                href={'https://console.cloud.google.com/apis/library/people.googleapis.com?project=' +
                  encodeURIComponent(status.project)}
                target="_blank"
                rel="noreferrer"
              >
                People API ↗
              </a> in your Google Cloud project. Allow read-only access to Contacts and Other Contacts for this
              mailbox. Photos appear only in conversations.
            </p>
          {/if}
          {#if a.photos_synced_at != null}
            <p>
              Matches refresh daily. Opening a conversation caches available photos on this Mac. Disconnecting
              clears this mailbox’s photo cache.
            </p>
            <div class="flex">
              <button
                class="outline"
                disabled={connecting || a.photos_syncing}
                onclick={() => photos(a.id, 'connect')}
              >
                Reconnect contacts
              </button>
              <button disabled={connecting || a.photos_syncing} onclick={() => photos(a.id, 'disconnect')}>
                Disconnect
              </button>
            </div>
          {/if}
          {#if photoError}<small class="warn">{photoError}</small>{/if}
        </div>
        {#if labels[a.id]}<LabelSettings account={a.id} prefs={labels[a.id]} />{/if}
        <details class="maintenance">
          <summary>Sync recovery</summary>
          <p>
            If conversations are missing, recheck Gmail against the workspace. This can take several minutes.
            Local notes and assignments are preserved.
          </p>
          <button class="outline" disabled={a.syncing} onclick={() => sync(a.id, true)}>
            Reconcile mailbox
          </button>
        </details>
      </div>
    {/each}
    <div class="box">
      <b>New accounts start read-only</b>
      <p>Your notes, tracks and reminders stay on this Mac.</p>
      {#if status.project}
        <p>
          <a
            href={'https://console.cloud.google.com/auth/audience?project=' +
              encodeURIComponent(status.project)}
            target="_blank"
            rel="noreferrer"
          >
            Check Google OAuth audience ↗
          </a>
        </p>
      {/if}
      {#if !status.configured || (page.url.searchParams.has('failed') && !status.accounts.length)}
        <p>
          Create a dedicated Google Cloud project, enable the <a
            href="https://console.cloud.google.com/apis/library/gmail.googleapis.com"
            target="_blank"
            rel="noreferrer"
          >
            Gmail API
          </a> and configure the OAuth audience. For External testing, add your address as a test user. Testing
          grants can expire after seven days.
        </p>
        <p>
          Create a <a href="https://console.cloud.google.com/auth/clients" target="_blank" rel="noreferrer">
            Desktop app client
          </a>, download its JSON and select it here.
        </p>
        <input
          type="file"
          accept=".json"
          aria-label="Google Desktop client"
          onchange={(e) => (file = e.currentTarget.files?.[0])}
        />
      {/if}
      {#if error}<div class="warn">{error}</div>{/if}
      <button
        class="primary"
        disabled={connecting || (!status.configured && !file)}
        onclick={() => connect()}
      >
        {status.accounts.length ? 'Add or reconnect account' : 'Connect Gmail'}
      </button>
    </div>
    {#if images}
      <h2 id="images">Remote images</h2>
      <div class="box">
        <select
          aria-label="Remote images"
          disabled={savingImages}
          value={images.mode}
          onchange={(e) => {
            const mode = e.currentTarget.value as ImagePrefs['mode']
            e.currentTarget.value = images!.mode
            void saveImages(mode)
          }}
        >
          <option value="always">Always show images</option>
          <option value="ask">Ask before showing images</option>
          <option value="trusted">Automatically show for trusted senders only</option>
        </select>
        {#if images.mode === 'trusted'}
          <form
            class="flex"
            onsubmit={(e) => {
              e.preventDefault()
              void saveImages('trusted')
            }}
          >
            <input
              aria-label="Trusted senders and domains"
              placeholder="alice@example.com, example.org"
              bind:value={trusted}
              disabled={savingImages}
            />
            <button class="outline" disabled={savingImages || trusted === images.trusted.join(', ')}>
              Save
            </button>
          </form>
          <small>
            Matches the From address or exact domain across all accounts. Sender addresses can be spoofed.
          </small>
        {/if}
        <p>
          Images load directly from external sites, which can reveal when you open a message. o3link filters
          obvious tracking pixels.
        </p>
        {#if imageError}<small class="warn">{imageError}</small>{/if}
      </div>
    {/if}
    <h2>Reminders</h2>
    <div class="box">
      <div class="flex">
        <b>Browser notifications</b><button class="right outline" onclick={toggleAlerts}>
          {status.alerts ? 'Disable' : 'Enable'}
        </button>
      </div>
      <p>Show a count when reminders come due while the mail tab is running. Email details stay private.</p>
      {#if denied}<small class="warn">Notifications are unavailable or blocked in this browser.</small>{/if}
    </div>
  {/if}
  <h2 id="whatsapp">WhatsApp</h2>
  <div class="box">
    <div class="flex">
      <b>Desktop names and media · o3chat</b>
      <button
        class="right outline"
        disabled={checking || (!desktop?.installed && !desktop?.enabled)}
        onclick={() => desktopAccess(!desktop?.enabled)}
      >
        {checking ? 'Checking…' : desktop?.enabled ? 'Disable' : 'Enable'}
      </button>
    </div>
    <p>
      Use contact names, photos, documents and voice notes already on this Mac. WhatsApp sync works
      independently.
    </p>
    {#if desktop && !desktop.installed}
      <small class="warn">Install o3chat.app in your Applications folder to use this feature.</small>
    {:else}
      <small>
        In System Settings → Privacy &amp; Security → Files &amp; Folders, look for <b>o3chat</b>. Python
        doesn’t need access.
      </small>
    {/if}
    {#if desktopError}<p role="alert" class="warn">{desktopError}</p>{/if}
    <a href="/whatsapp">Open WhatsApp</a>
  </div>
  <h2>Projects</h2>
  <p>Each project has a name and Gmail query. Multiple matches stay Unsorted. Manual choices stick.</p>
  {#each [...projects, added] as p (p.id)}
    <form
      class="flex"
      onsubmit={(e) => {
        e.preventDefault()
        void save(p)
      }}
    >
      <ProjectIcon
        project={p}
        choose={(icon) => {
          p.icon = icon
        }}
      />
      <input type="color" aria-label="Project color" bind:value={p.color} />
      <input required placeholder="Project name" bind:value={p.name} />
      <select aria-label="Project group" bind:value={p.category}>
        <option>Work</option><option>Personal</option>
      </select>
      <input placeholder="Gmail query" bind:value={p.gmail_query} />
      <button class="outline">
        {#if p.id}<Check />Save{:else}<Plus />Add{/if}
      </button>
    </form>
  {/each}
</div>

<style>
  .contactPhotos {
    border-top: 1px solid #e1e9e6;
    margin-top: 16px;
    padding-top: 14px;
  }
  .contactPhotos p {
    margin-bottom: 8px;
  }
</style>
