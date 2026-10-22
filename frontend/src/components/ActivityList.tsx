import type { AuditEvent } from "../api/types";
import { formatDateTime, humanizeAction } from "../lib/format";

function summarizeChanges(event: AuditEvent): string {
  const entries = Object.entries(event.changes ?? {});
  if (!entries.length) return "";
  return entries
    .slice(0, 3)
    .map(([field, change]) => `${field.replaceAll("_", " ")}: ${String(change.from ?? "—")} → ${String(change.to ?? "—")}`)
    .join("; ");
}

export function ActivityList({ events }: { events: AuditEvent[] }) {
  return (
    <ol className="divide-y divide-line">
      {events.map((event) => (
        <li key={event.id} className="px-5 py-3">
          <div className="flex items-baseline justify-between gap-3">
            <p className="text-sm font-medium text-ink">{humanizeAction(event.action)}</p>
            <time className="shrink-0 text-xs text-muted" dateTime={event.created_at}>
              {formatDateTime(event.created_at)}
            </time>
          </div>
          <p className="mt-0.5 text-sm text-muted">
            {event.actor_name} · {event.entity_label || `${event.entity_type} ${event.entity_id}`}
          </p>
          {summarizeChanges(event) && <p className="mt-0.5 truncate font-mono text-xs text-subtle">{summarizeChanges(event)}</p>}
        </li>
      ))}
    </ol>
  );
}
