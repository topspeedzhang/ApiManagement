import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { auditLogs, type AuditLogEntry } from "../lib/api";

const EVENT_COLORS: Record<string, string> = {
  KEY_VALUE_VIEWED:        "bg-amber-50 text-amber-700 border-amber-200",
  KEY_CREATED:             "bg-green-50 text-green-700 border-green-200",
  KEY_UPDATED:             "bg-blue-50 text-blue-700 border-blue-200",
  KEY_DELETED:             "bg-red-50 text-red-700 border-red-200",
  VAULT_UNLOCKED:          "bg-indigo-50 text-indigo-700 border-indigo-200",
  VAULT_LOCKED:            "bg-slate-50 text-slate-700 border-slate-200",
  PASSWORD_CHANGED:        "bg-purple-50 text-purple-700 border-purple-200",
  MCP_TOKEN_CREATED:       "bg-teal-50 text-teal-700 border-teal-200",
  MCP_TOKEN_REVOKED:       "bg-orange-50 text-orange-700 border-orange-200",
  HEALTH_CHECK_RUN:        "bg-cyan-50 text-cyan-700 border-cyan-200",
};

function formatTime(iso: string): string {
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return iso;
  }
}

function EventBadge({ event }: { event: string }) {
  const cls = EVENT_COLORS[event] ?? "bg-vault-stone text-vault-muted border-vault-hairline";
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded text-xs font-mono border ${cls}`}>
      {event}
    </span>
  );
}

export function AuditLogPage() {
  const { t } = useTranslation();
  const [logs, setLogs] = useState<AuditLogEntry[]>([]);
  const [eventTypes, setEventTypes] = useState<string[]>([]);
  const [filterEvent, setFilterEvent] = useState("");
  const [loading, setLoading] = useState(true);
  const [offset, setOffset] = useState(0);
  const LIMIT = 50;

  async function load(off = 0, ev = filterEvent) {
    setLoading(true);
    try {
      const data = await auditLogs.list({
        limit: LIMIT,
        offset: off,
        event: ev || undefined,
      });
      setLogs(data);
      setOffset(off);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
    auditLogs.eventTypes().then(setEventTypes).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function handleFilterChange(ev: string) {
    setFilterEvent(ev);
    load(0, ev);
  }

  return (
    <div className="p-8 max-w-4xl">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-xl font-semibold text-vault-text">{t("audit.title")}</h1>
          <p className="text-vault-muted text-sm mt-1">{t("audit.subtitle")}</p>
        </div>
        <button
          className="btn-ghost text-sm border border-vault-border"
          onClick={() => load(0)}
          disabled={loading}
        >
          {loading ? "…" : t("audit.refresh")}
        </button>
      </div>

      {/* Filter */}
      <div className="flex items-center gap-3 mb-4">
        <label className="text-xs text-vault-muted uppercase tracking-wide whitespace-nowrap">
          {t("audit.filterEvent")}
        </label>
        <select
          className="input max-w-xs"
          value={filterEvent}
          onChange={(e) => handleFilterChange(e.target.value)}
        >
          <option value="">{t("audit.allEvents")}</option>
          {eventTypes.map((ev) => (
            <option key={ev} value={ev}>{ev}</option>
          ))}
        </select>
        {filterEvent && (
          <button
            className="text-xs text-vault-accent hover:underline"
            onClick={() => handleFilterChange("")}
          >
            {t("common.clearFilters")}
          </button>
        )}
      </div>

      {/* Table */}
      {logs.length === 0 && !loading ? (
        <div className="card text-center py-12">
          <p className="text-vault-muted text-sm">{t("audit.empty")}</p>
          <p className="text-xs text-vault-muted mt-1">{t("audit.emptyHint")}</p>
        </div>
      ) : (
        <div className="card overflow-hidden p-0">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-vault-border bg-vault-stone/40">
                <th className="text-left text-xs font-medium text-vault-muted uppercase tracking-wide px-4 py-3 w-44">
                  {t("audit.cols.time")}
                </th>
                <th className="text-left text-xs font-medium text-vault-muted uppercase tracking-wide px-4 py-3">
                  {t("audit.cols.event")}
                </th>
                <th className="text-left text-xs font-medium text-vault-muted uppercase tracking-wide px-4 py-3">
                  {t("audit.cols.actor")}
                </th>
                <th className="text-left text-xs font-medium text-vault-muted uppercase tracking-wide px-4 py-3">
                  {t("audit.cols.keyId")}
                </th>
              </tr>
            </thead>
            <tbody>
              {logs.map((log) => (
                <tr
                  key={log.id}
                  className="border-b border-vault-border last:border-0 hover:bg-vault-stone/20"
                >
                  <td className="px-4 py-2.5 text-xs text-vault-muted whitespace-nowrap">
                    {formatTime(log.occurred_at)}
                  </td>
                  <td className="px-4 py-2.5">
                    <EventBadge event={log.event} />
                  </td>
                  <td className="px-4 py-2.5 text-xs text-vault-muted">
                    {log.actor ?? "—"}
                  </td>
                  <td className="px-4 py-2.5 text-xs text-vault-muted">
                    {log.api_key_id ? `#${log.api_key_id}` : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Pagination */}
      {(logs.length === LIMIT || offset > 0) && (
        <div className="flex justify-between items-center mt-4">
          <button
            className="btn-secondary text-sm"
            disabled={offset === 0 || loading}
            onClick={() => load(offset - LIMIT)}
          >
            ← {t("audit.prev")}
          </button>
          <span className="text-xs text-vault-muted">
            {t("audit.page", { from: offset + 1, to: offset + logs.length })}
          </span>
          <button
            className="btn-secondary text-sm"
            disabled={logs.length < LIMIT || loading}
            onClick={() => load(offset + LIMIT)}
          >
            {t("audit.next")} →
          </button>
        </div>
      )}
    </div>
  );
}
