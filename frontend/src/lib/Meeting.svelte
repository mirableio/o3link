<script lang="ts">
  import { Video, MapPin, Users, ChevronDown, CalendarDays, CalendarX2 } from '@lucide/svelte'
  import { time, type Message } from './api'
  let {
    event,
    message,
    showTitle,
  }: { event: NonNullable<Message['event']>; message: Message; showTitle: boolean } = $props()
  const dateOf = (s: string) => new Date(s.length === 10 ? s + 'T00:00:00' : s)
  const day = (d: Date) =>
    d.toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' })
  const zone = (d: Date) =>
    new Intl.DateTimeFormat('en-GB', { timeZoneName: 'shortOffset' })
      .formatToParts(d)
      .find((x) => x.type === 'timeZoneName')?.value
  let start = $derived(dateOf(event.start)),
    allDay = $derived(event.start.length === 10)
  let end = $derived.by(() => {
    if (!event.end) return null
    const value = dateOf(event.end)
    if (allDay) value.setDate(value.getDate() - 1)
    return value
  })
  let across = $derived(end && day(end) !== day(start))
  let people = $derived.by(() => {
    const list =
      event.people ??
      [event.organizer, ...event.attendees].map((s) => ({ email: s.replace(/^mailto:/i, ''), name: '' }))
    return list.filter(
      (p, i) => p.email && list.findIndex((q) => q.email.toLowerCase() === p.email.toLowerCase()) === i,
    )
  })
  let cancelled = $derived(
    event.status === 'CANCELLED' ||
      event.method === 'CANCEL' ||
      (!event.response && /^cancell?ed(?: event)?:/i.test(message.subject)),
  )
  const responses: Record<string, string> = {
    ACCEPTED: 'Accepted',
    DECLINED: 'Declined',
    TENTATIVE: 'Tentative',
  }
  let status = $derived(
    responses[event.response || ''] ||
      message.subject.match(/^(Accepted|Declined|Tentative|Updated invitation):/i)?.[1] ||
      'Invitation',
  )
  let meeting = $derived.by(() => {
    for (const text of [event.conference, message.body, event.location, event.description]) {
      const url = text
        ?.match(
          /https:\/\/(?:meet\.google\.com\/[\w-]+|(?:[\w-]+\.)*zoom\.us\/(?:j|my|s|w|wc)\/|teams\.(?:microsoft|live)\.com\/(?:l\/meetup-join|meet)\/)[^\s<>"']*/i,
        )?.[0]
        ?.replace(/[.,;)]+$/, '')
      if (url) {
        const host = new URL(url).hostname
        return {
          url,
          provider: host === 'meet.google.com' ? 'Google Meet' : host.endsWith('zoom.us') ? 'Zoom' : 'Teams',
        }
      }
    }
  })
  let location = $derived(event.location.trim())
  let calendarFiles = $derived(
    message.files.map((file, index) => ({ ...file, index })).filter((f) => /\.ics$/i.test(f.name)),
  )
</script>

<div class="meeting" class:cancelled>
  <div class="mainInfo">
    {#if cancelled}
      <div class="cancelIcon"><CalendarX2 size={23} /></div>
    {:else}
      <div class="dateTile">
        <span>{start.toLocaleDateString('en-US', { month: 'short' })}</span><strong>{start.getDate()}</strong>
      </div>
    {/if}
    <div class="info">
      {#if cancelled}<strong class="cancelLabel">Event cancelled</strong>{/if}
      {#if showTitle && event.title}<strong class="eventName">{event.title}</strong>{/if}
      <div class="schedule">
        <div class="when">
          {day(start)}
          {#if !cancelled}<span class="status" class:negative={status === 'Declined'}>{status}</span>{/if}
        </div>
        <div class="hours">
          {#if allDay}All day{:else}{time(start.getTime())}{/if}{#if end && (!allDay || across)}
            {' – '}{#if across}{day(end)}
            {/if}{#if !allDay}{time(end.getTime())}{/if}{/if}
          {#if !allDay}<small>{zone(start)}</small>{/if}
        </div>
      </div>
      {#if !cancelled && location && !/https?:\/\//i.test(location)}<div class="infoLine">
          <MapPin />{location}
        </div>{/if}
      {#if !cancelled && people.length > 2}<div class="infoLine">
          <Users /><span>
            {people
              .slice(0, 4)
              .map((p) => p.name || p.email)
              .join(', ')}{people.length > 4 ? ' +' + (people.length - 4) : ''}
          </span>
        </div>{/if}
    </div>
    {#if meeting && !cancelled}
      <a class="primary" href={meeting.url} target="_blank" rel="noopener noreferrer">
        <Video />Join {meeting.provider}
      </a>
    {/if}
  </div>
  <details>
    <summary><ChevronDown />{cancelled ? 'Event details' : 'Invitation details'}</summary>
    <div class="extra">
      {#if people.length}<b>{event.method === 'REPLY' ? 'Organizer and respondent' : 'Participants'}</b>
        {#each people as p}<div>
            {p.name && p.name !== p.email ? p.name + ' · ' : ''}{p.email}
          </div>{/each}{/if}
      {#each calendarFiles as file, i}
        {#if !calendarFiles.slice(0, i).some((other) => other.name === file.name && other.size === file.size)}
          <a
            class="download"
            href={'/api/messages/' + message.id + '/files/' + file.index}
            download={file.name}
          >
            <CalendarDays />{file.name}
          </a>
        {/if}
      {/each}
      {#if location && (cancelled || /https?:\/\//i.test(location))}<p>{@render links(location)}</p>{/if}
      {#if event.description}<p>{@render links(event.description)}</p>{/if}
      {#if message.body}<p dir="auto">{@render links(message.body)}</p>{/if}
    </div>
  </details>
</div>
{#snippet links(text: string)}{#each text.split(/(https?:\/\/[^\s<>"]+)/gi) as chunk, i}{#if i % 2}<a
        href={chunk}
        target="_blank"
        rel="noopener noreferrer"
      >
        {chunk}
      </a>{:else}{chunk}{/if}{/each}{/snippet}

<style>
  .meeting {
    margin: 16px 0 0 45px;
    border: 1px solid #dbe6e1;
    border-radius: 14px;
    overflow: hidden;
    container-type: inline-size;
    background: white;
  }
  .mainInfo {
    display: flex;
    align-items: center;
    gap: 18px;
    padding: 22px;
    flex-wrap: wrap;
  }
  .cancelled {
    border-color: #ebd7d4;
  }
  .cancelled .mainInfo {
    align-items: flex-start;
    flex-wrap: nowrap;
    padding: 18px 20px;
    gap: 13px;
    background: #fff8f7;
  }
  .cancelIcon {
    display: grid;
    place-items: center;
    flex: none;
    width: 40px;
    height: 40px;
    border-radius: 10px;
    background: #fae4e1;
    color: #a03d36;
  }
  .cancelLabel {
    display: block;
    color: #a03d36;
    font-size: 15px;
    margin-bottom: 5px;
  }
  .cancelled .schedule {
    display: flex;
    flex-wrap: wrap;
    gap: 3px 12px;
    color: #66605e;
  }
  .cancelled .when,
  .cancelled .hours {
    margin: 0;
    font-size: 14px;
    font-weight: 400;
    line-height: 1.4;
  }
  .cancelled details {
    border-color: #f0e3e1;
  }
  .cancelled summary {
    background: white;
  }
  .dateTile {
    overflow: hidden;
    text-align: center;
    color: #165b4b;
    border: 1px solid #cfe1da;
    border-radius: 10px;
    width: 62px;
    background: #f6fbf9;
  }
  .dateTile span {
    display: block;
    text-transform: uppercase;
    letter-spacing: 1px;
    font-size: 11px;
    font-weight: 650;
    background: #deefe8;
    padding: 4px;
  }
  .dateTile strong {
    display: block;
    font-size: 26px;
    padding: 3px;
  }
  .info {
    flex: 1 1 250px;
    min-width: 0;
    overflow-wrap: anywhere;
  }
  .eventName {
    display: block;
    margin-bottom: 6px;
    font-size: 18px;
  }
  .when,
  .hours,
  .infoLine,
  summary {
    display: flex;
    align-items: center;
    gap: 9px;
    flex-wrap: wrap;
  }
  .when {
    font-weight: 600;
    font-size: 16px;
    line-height: 1.4;
  }
  .hours {
    margin-top: 5px;
    font-size: 16px;
    font-variant-numeric: tabular-nums;
  }
  .status {
    color: #17624d;
    background: #e5f5ee;
    font-size: 12px;
    padding: 2px 7px;
    border-radius: 5px;
  }
  .negative {
    color: #973a39;
    background: #fae6e3;
  }
  .infoLine {
    margin-top: 9px;
    color: #586661;
    font-size: 13px;
    flex-wrap: nowrap;
  }
  .primary {
    padding: 11px 16px;
  }
  details {
    border-top: 1px solid #e5ece9;
  }
  .meeting summary {
    padding: 11px 20px;
    font-size: 13px;
    color: #566861;
    background: #fafcfb;
    cursor: pointer;
    list-style: none;
  }
  summary::-webkit-details-marker {
    display: none;
  }
  details[open] summary :global(svg) {
    transform: rotate(180deg);
  }
  .extra {
    padding: 16px 20px;
    line-height: 1.6;
    overflow-wrap: anywhere;
  }
  .extra p {
    white-space: pre-wrap;
  }
  .extra a {
    display: inline;
    color: var(--green);
    padding: 0;
    text-decoration: underline;
  }
  .extra .download {
    display: flex;
    justify-content: start;
    margin-top: 10px;
  }
  @container (max-width:560px) {
    .mainInfo {
      padding: 15px;
      gap: 12px;
    }
    .info {
      flex-basis: 170px;
    }
    .primary {
      width: 100%;
    }
  }
  @media (max-width: 760px) {
    .meeting {
      margin-left: 0;
    }
  }
</style>
