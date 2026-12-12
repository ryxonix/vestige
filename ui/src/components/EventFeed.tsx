import { EVENT_TONES } from "../lib/labels";
import { fmtTime } from "../lib/format";
import type { EventRecord } from "../types";

export function EventFeed({
  events,
  newestFirst = true,
  limit = 240,
  showSeq = false,
}: {
  events: EventRecord[];
  newestFirst?: boolean;
  limit?: number;
  showSeq?: boolean;
}) {
  const list = events.slice(-limit);
  const ordered = newestFirst ? [...list].reverse() : list;

  if (ordered.length === 0) {
    return (
      <div className="feed-empty">
        <span className="mono">NO EVENTS YET</span>
        <p>The event log fills as the worker reaches each stage.</p>
      </div>
    );
  }

  return (
    <div className="event-feed" role="log" aria-label="Scan events">
      {ordered.map((event) => {
        const tone = EVENT_TONES[event.type] ?? "ink";
        return (
          <div className={`event-row tone-${tone}`} key={event.seq}>
            {showSeq ? <span className="event-seq mono">{event.seq}</span> : null}
            <span className="event-time mono">{fmtTime(event.at)}</span>
            <span className="event-type mono">{event.type.replace(/_/g, " ")}</span>
            <span className="event-copy">
              <span className="event-title">{event.title}</span>
              {event.detail ? <span className="event-detail">{event.detail}</span> : null}
            </span>
          </div>
        );
      })}
    </div>
  );
}
