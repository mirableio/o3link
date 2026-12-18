# Engineering practices for o3link

Use this guide when designing a feature or reviewing a change. Start with three questions.

1. What happens if the mailbox grows tenfold?
2. What happens if two operations finish in the opposite order?
3. If the operation fails halfway through, what could the user lose, and how would they know?

The examples below come from the December 2026 review. **Observed** describes the app at review time. **Recommended** describes work to consider. The checks describe the behavior we want to preserve or achieve.

## 1. Protect work that Gmail cannot restore

**Rule.** Decide who owns each field. Gmail owns message labels and delivery history. The user owns private notes, titles, task links and manual project choices. Cached bodies and icons can be fetched again. Give each category different conflict and cleanup rules.

**Observed.** [Reader.svelte](frontend/src/lib/Reader.svelte) queues note saves within a tab and restores drafts from session storage. The [edit endpoint](backend/main.py) accepts a replacement note even if another tab saved a newer value. The review reproduced this on an isolated database copy. Task and link edits also replace whole collections.

**Recommended.** Send the note value the editor started from along with the new text. Compare and save in the same SQLite transaction. If the stored note changed, keep the draft and show both versions. If the stored text already equals the submitted text, treat the retry as successful. Apply the same check to restored drafts. Prefer adding or removing one link or task at a time.

For Gmail actions, preserve the message IDs visible when the user acted. [Mail actions](backend/mail_actions.py) already use this approach for archive and read changes. A new reply should neither block the action nor get swept into it. Keep automatic read-on-open separate from explicit user actions.

**Check.** Edit a note in two tabs, save one and reload the other with a pending draft. Both versions should remain recoverable. Then archive a thread while a reply arrives and confirm the new message stays in Inbox.

## 2. Keep ordinary sync proportional to what changed

**Observed.** [Gmail sync](backend/gmail.py) reads incremental history, but any change can trigger Inbox, Sent, Snoozed, attachment, invitation and per-project discovery. With four project rules that means nine searches before pagination and metadata fetches.

**Recommended.** For routine changes, inspect affected thread IDs and refresh only the metadata and classifications that could have changed. Retain broader reconciliation for initial setup, invalid history cursors, rule changes and periodic repair. Keep discovery where history cannot establish membership reliably, especially snooze state.

- Commit the new history cursor only after the corresponding work succeeds.
- Make replay safe. Reprocessing a batch must preserve manual assignments and avoid duplicates.
- Keep network calls outside SQLite write transactions. Let optional prefetch yield to interactive reads.
- Measure requests per sync as well as elapsed time.

**Check.** Change one read label, then compare the resulting request count with a full reconciliation. Interrupt a batch before saving its cursor and replay it. Check for missed replies, duplicate threads and overwritten local edits.

## 3. Bound work before the expensive step

A display limit saves little if the server has already loaded, parsed and serialized every result. Follow the request from SQLite to the browser.

| Surface | Observed | Recommended behavior |
| --- | --- | --- |
| [Workspace](backend/conversations.py) | Ordinary views count and sort lightweight rows, then build 50 summaries at a time. | Keep counts global and ordering deterministic. Recheck the page boundary after sync. |
| [Search](frontend/src/routes/mail/%5B%5Bconversation%5D%5D/+page.svelte) | Combined Gmail search still receives all local matches. Archived and I sent last can build every candidate summary before paging. | Filter on lightweight fields first. Page local matches independently and merge by conversation ID. Preserve counts outside the selected project or track. |
| [Reader](frontend/src/lib/Reader.svelte) | Opening a conversation prepares every visible message, including alternative representations and quoted history. | Load a lightweight message index, prepare bodies near the initial target and fetch more as the user scrolls. Defer alternate HTML when Reader is already sufficient. |

**Measured example.** On an isolated in-memory copy, a fully cached 50-message conversation took 2.08 seconds to prepare on the first request and 18 ms on the next. Both responses were about 7.8 MB. The presentation cache improved CPU time while leaving transfer and browser work unchanged. These are observations from one mailbox, not performance targets.

**Preserve the reading experience.** A direct message link, restored scroll position or unread target should open in the right place. Keep the full navigator usable. Loading older content above the viewport should leave the same text under the reader’s eyes. Keep message IDs available for actions even when bodies are deferred.

**Check.** Compare cold and warm preparation time, response bytes and rendered rows. Cross a page boundary with both scrolling and keyboard navigation. Open a result, return to the list and verify the position. Try a new arrival during pagination and a search whose only match is beyond the first page.

## 4. Coordinate refreshes and make delays understandable

**Observed.** The [mail page](frontend/src/routes/mail/%5B%5Bconversation%5D%5D/+page.svelte) polls every seven seconds, checks on focus and refreshes after changes. List and search requests already discard some stale responses. Status polls can still overlap.

**Recommended.** Allow one status request at a time. If another refresh becomes necessary, run one follow-up. Slow polling in hidden tabs and check promptly on return. Before applying a response, verify that its account, query and open thread still match. Discard obsolete reads without silently dropping writes.

Use the existing list behavior as a model. It starts fetching about 15 rows before the end, shows “Loading more conversations…” after 250 ms and offers Retry on failure. Keep visible content in place during background refresh. Avoid interrupting reading with a loading dialog.

**Check.** Delay an old search until after a new one finishes. Switch projects during a page fetch. Bring a hidden tab back while a poll is running. The newest view should win, without duplicate rows or a stuck progress indicator.

## 5. Bound cache maintenance as well as cache size

**Observed.** [Cache eviction](backend/db.py) walks cached bodies and calculates their sizes after writes. At review time the cache held about 20 MB against a 150 MB limit. Most scans found nothing to evict.

**Recommended.** Calculate byte size when storing a body. Use that metadata for a cheap capacity check and prune least recently used bodies in batches near the limit. Account for replacements and deletions. Keep cleanup independent of notes, stars, tasks and links.

For optional assets, follow the [sender icon cache](backend/icons.py). Share simultaneous requests, retry misses less often, and keep a usable old image when refresh fails. Avoid sending mailbox content to an icon provider. A domain alone can still reveal a relationship.

**Check.** Exercise insert, replace and purge with a small cache limit in an isolated database. Confirm that opening an evicted conversation recovers its content and preserves all personal metadata.

## 6. Make failures visible and recoverable

**Observed.** Gmail actions report errors, but several reader controls call save directly. A failed priority, Waiting, title or link edit can leave the user unsure whether anything changed.

**Recommended.** Share a small error handler across local controls. Keep unsaved input, explain which operation failed and offer a safe retry. Only show “Saved” after confirmation. If Gmail may have accepted a change before a timeout, reread the affected state before repeating it. Keep message bodies, addresses and credentials out of diagnostic logs.

**Check.** Simulate a failed save, a slow save followed by another edit, and a successful write whose response was lost. Verify the visible state and the persisted state after reopening.

## 7. Keep changes small enough to verify

- **Split by responsibility.** When changing [the mail page](frontend/src/routes/mail/%5B%5Bconversation%5D%5D/+page.svelte), consider separating search, pagination or Gmail actions if they can be tested independently. Extract reader controls as their behavior grows. File length alone is a weak reason to rewrite working code.
- **Give layout rules one home.** The sender column has overlapping width rules in [app.css](frontend/src/lib/app.css) and surrounding layout adjustments in [local.css](frontend/src/lib/local.css). Consolidate related rules when touching them. Check full-width, split and phone layouts with long names and mixed writing directions.
- **Fix recurring email patterns structurally.** For example, recognize a reply attribution and its adjacent quoted block together. Pair a positive example with a similar message whose original text must remain visible. Use anonymized fixtures. Keep intentional sender preferences in configuration.
- **Choose the smallest useful regression check.** Prioritize silent data loss, interrupted sync, pagination boundaries, read and archive races, cache cleanup, and recurring quote or signature errors. Use an isolated `O3LINK_HOME` for destructive checks. Never exercise Gmail writes against a live mailbox as part of an automated test.

Run `make check` for lint and type diagnostics and `make build` after frontend changes. Verify the affected workflow separately. Record what was measured and what remains untested.

## When to stop

Keep the local FastAPI process, SQLite and Svelte unless measurements show a specific limit. Before adding a worker service, search index, virtualized list or new state library, identify the remaining bottleneck after the simpler fix and the check that would prove the added machinery helped.
