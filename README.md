# o3link

A local Gmail reader and personal workspace for macOS. FastAPI serves the SvelteKit build on loopback. Accounts start read-only. Optional Gmail actions change read status and Inbox membership. Reply and snooze in Gmail.

## Start

Install uv, Bun and tmux. From this checkout run

```sh
make setup
make start
```

`make start` builds the frontend when needed, starts o3link in a detached tmux session and opens [Mail](http://127.0.0.1:8471/mail). You can close the terminal. Running it again reopens the same instance.

- `make attach` shows the server logs. Press **Ctrl+B**, then **D** to detach.
- `make stop` shuts down the server. After backend changes, run `make stop && make start`.

Open [Settings](http://127.0.0.1:8471/settings). In a dedicated [Google Cloud project](https://console.cloud.google.com/projectcreate), enable the Gmail API, configure the OAuth audience and create a [Desktop app client](https://console.cloud.google.com/auth/clients). For External testing, add your Gmail account as a test user. [Testing refresh tokens](https://developers.google.com/identity/protocols/oauth2#expiration) can expire after seven days. Download the client JSON, choose it in Settings, and connect through the browser. Reconnect the same account if authorization expires.

**Enable Gmail actions** in Settings for each existing account. Reuse the Desktop client, choose the same address and grant [gmail.modify](https://developers.google.com/workspace/gmail/api/auth/scopes). Google includes sending in this scope. The app only edits INBOX and UNREAD. Check for “Gmail actions enabled” after returning. Use Reconnect on that account to renew the grant.

**Contact photos** are optional per mailbox. Enable the [People API](https://console.cloud.google.com/apis/library/people.googleapis.com) in the Desktop client’s project. In Settings choose **Connect contacts** and sign in to the same mailbox. Allow both read-only contacts scopes. A separate Keychain entry stores the contacts refresh token. The app refreshes email-to-photo matches daily, prefers saved contacts over Other Contacts, and fetches photos from Google on demand independently of email image settings. Disconnect removes the local contacts token and cached matches and images from the active database. Existing backups retain their copies until rotation.

**Settings → Reading → Mark conversations as read when opened** is on by default for accounts with Gmail actions enabled. The reader scrolls to the latest unread reply first. A manual unread flag or Undo stays in place until you reopen the conversation. Use the toolbar or the row menu to archive (E), move back to Inbox, mark read (Shift+I) or mark the latest message unread (Shift+U). Shortcuts act on the open conversation. Use a message’s … menu to mark it and later replies unread. Read, unread and archive apply to the messages shown when you act. New replies keep their Inbox and unread status. Move to Inbox includes all eligible messages in the conversation. Undo (Z) is available for 10 seconds and targets only changed messages. Archiving preserves local work.

Add project names and Gmail queries in Settings. A single match assigns a newly discovered thread. Manual project choices, including Unsorted, always take precedence. Editing the project queries reevaluates automatic assignments for active mail while keeping established associations on organized threads. Use the row menu to correct them. Press `?` in mail for a shortcut guide. Use `⌘K` or `Ctrl K` to find commands, projects, tracks and tasks. Inside a thread the palette adds actions for that conversation. Use the arrow keys to select, Enter to run and Escape to dismiss.

Search with / and Enter. Search keeps the selected project and track, clears temporary filters, and includes archived mail. Unsorted starts with all projects. Local matches appear while Gmail searches your connected mailboxes. Click a count to widen the search. A + means the count is provisional. Use More results to fetch another page. Clearing the query restores the previous view. J and K navigate conversations. Escape returns to the list.

## Mail and reminders

**Workspace** includes Inbox, discoverable snoozed conversations, recent sent and recently archived mail, and conversations you organized. The sent and archive windows are 30 days. Older search hits appear under **Search results**. Merely reading one keeps it temporary. Add a note, star, task link, manual project choice, priority or follow-up to keep it in Workspace.

Normal refresh uses Gmail history. Initial setup, an expired history cursor or **Settings → Sync recovery → Reconcile mailbox** checks the full active set and tracked conversations. Daily discovery refreshes aliases, labels, snooze status and search hints. Sync publishes metadata first. A separate worker per account then caches missing bodies for up to ten Inbox conversations per pass, newest first. It skips drafts, trash and spam. Near the 150 MB body cache limit, only new arrivals are eligible for prefetch. Search-only results stay on demand. Opening a thread shares an in-progress fetch. Prefetch never marks messages as read or requests external images. Attachment and invitation icons are estimates until the body arrives.

The reader shows cached messages and the conversation map first. It requests one missing message individually or fetches the thread if several are missing. In **Reader view**, the first message shows its quoted history inline because it may be the only copy. Use the quote button to collapse it. Later messages keep quotes folded. Reader view folds explicitly marked sender signatures separately from quoted replies. Expand **Signature** to see the formatted block and load its images under your image preferences. Original layout keeps the complete message. Designed emails open in **Original layout**, which renders sanitized HTML and embedded CSS inside a script-free sandbox. Use the message’s **…** menu to switch between Original, Reader and Plain for this visit. The separate **Default for** selector remembers a view for that exact sender address. Choose Auto to restore detection. Unavailable views fall back to detection. Wide reading panes use the browser viewport for desktop media queries. Narrow panes use their own width. The reader fits oversized tables and can shrink the message by up to 10% for small overflows. External stylesheets and fonts are blocked. The reader upgrades HTTP image sources and HTML background image attributes to HTTPS without an insecure fallback. HTTPS images load by default directly from their hosts, which can reveal when you open a message. In **Settings → Remote images**, you can require a click for each message or allow automatic loading only for specific From addresses or exact domains. Embedded raster images referenced by Content-ID load from Gmail on demand, even when remote images are blocked. Regular attachments download on request. The server reuses recently parsed messages and inline image references in memory. The browser can privately cache embedded images for an hour.

Keep the server running for sync. In-app reminders work from SQLite even offline. Optional browser notifications in Settings display only the due count while the mail tab is running. Background tab throttling can delay them.

## Sender icons

Priority flags take precedence. Otherwise the list shows Google Calendar events, contact photos or matching website icons. When you are the only sender, the list uses your account photo or the sending alias’s photo if available. Group conversations use the first external sender with a contact photo, in order of first appearance. Without a photo, a service icon appears only when all external senders share it. Calendar and Docs use local images. The backend sends registrable website domains to Google S2 for inbox icons in the background and other visible icons on demand. This can disclose correspondents’ domains to Google. No email addresses, subjects or message bodies are sent for favicons. These lookups are independent of remote images inside messages. SQLite keeps successful icons for 90 days before refreshing, retries missing icons after 7 days and keeps old images if a refresh fails.

Default rules live in `backend/sender_icons.json`. To override them privately, create `sender_icons.json` in the data directory and restart the server. For example,

```json
{
  "senders": {
    "alerts@example.org": "example.com",
    "private@example.org": null
  },
  "domains": {
    "mail.example.org": "example.com"
  }
}
```

Exact sender rules override contact photos and domain rules. Domain rules match subdomains, with the most specific match first. Use a lowercase registrable domain, `"docs"`, `"calendar"` or `null` to suppress the icon. A null domain rule still allows personal contact photos.

## Data

The default directory is `~/Library/Application Support/o3link`. It contains the Desktop client configuration, SQLite database including cached mail, and up to seven local snapshots. Treat them as private. Refresh tokens use macOS Keychain. Unsaved note drafts use the current tab's session storage. The database and backups are unencrypted files.

Temporary search metadata is eligible for cleanup after 30 days without a search hit or open. Organized conversations are protected. Older snapshots may contain expired records.

Run `uv run python -m backend.db backup` for an extra snapshot or `uv run python -m backend.db clear-cache` to remove live cached bodies. Stop the server first to clear its memory caches. Inbox prefetch resumes on restart. Snapshots can still contain mail. To restore, stop the server, move the current SQLite file and its WAL and SHM companions to a safe directory, copy the chosen snapshot to `o3link.sqlite`, then restart. Keep the Desktop client file and Keychain entries.

## Development

See [Engineering practices](BEST_PRACTICES.md) for design guidance, examples from o3link and focused regression checks.

`make dev` starts FastAPI and Vite. Use http://127.0.0.1:5173 for development. Run only one backend for a data directory. Set `O3LINK_HOME` to use an isolated directory. Run `make check` for Python lint, type checks and Svelte diagnostics. `make build` refreshes static assets.


## WhatsApp

[WhatsApp](http://127.0.0.1:8471/whatsapp) reads the local archive from an independently authenticated wacli (tested with 0.28). Every `make start` checks for an existing sync, even when the web server is already running. If wacli is linked and idle, it starts `wacli sync --follow` in a separate tmux session with quiet presence and unlimited reconnects. Run `make start` again after a reboot. `make stop` stops only the web server. To stop the follower, find its `o3link-wacli-` session with `tmux ls`, attach with `tmux attach -t SESSION` and press Ctrl+C. Set `O3LINK_WACLI` to the executable if it is outside PATH. Mail works without these tools.

The optional native o3chat helper reads WhatsApp Desktop contact names and cached media on macOS. Install it from the sibling checkout with `make -C ../../o3chat/desktop install`. Set `O3LINK_O3CHAT` if the app lives outside `~/Applications/o3chat.app`. Enable it in [Settings → WhatsApp](http://127.0.0.1:8471/settings#whatsapp). Allow o3chat in System Settings → Privacy & Security → Files & Folders. Python needs no Desktop access. If macOS blocks the first check, enable access there and retry in o3link. Install Poppler for first-page PDF previews.

WhatsApp link cards use the optional o3chat Desktop helper’s `previews` operation. The reader uses only locally cached previews and falls back to clickable web links when unavailable.

With optional `ffmpeg` and `ffprobe` on PATH, Shared media and the conversation can fold lower-resolution copies of uncaptioned JPEGs and short MP4s cached by wacli. Matching runs locally within a page of messages. Use **Show other versions** in Shared media to see both copies.

Archived chats stay out of All chats and Unread. They remain accessible through Archived, search, stars and direct links. Archive and Unarchive ask for confirmation before changing WhatsApp. Opening chats leaves read status alone. Mark read sends WhatsApp read receipts through the selected or latest loaded incoming message, subject to WhatsApp privacy settings. This can notify senders. Mark unread sets a chat marker and does not undo receipts. Fetch requests missing attachments up to 50 MiB. The media panel covers loaded history. Search uses wacli's local index and displays matches within the current project.

Titles, notes, stars and chat assignments live in the local workspace, scoped to the archive. Projects are shared with Mail. Existing projects start in Work. Use Settings to move them to Personal. A project can have an empty Gmail query.
