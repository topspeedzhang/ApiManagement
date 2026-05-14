import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { health, type HealthSummary, type KeyHealthResult, ApiError } from "../lib/api";

function StatusDot({ status }: { status: string }) {
  const colors: Record<string, string> = {
    ok: "bg-green-400",
    invalid: "bg-red-400",
    quota: "bg-yellow-400",
    error: "bg-red-500",
    unknown: "bg-vault-muted",
  };
  return (
    <span
      className={`inline-block w-2.5 h-2.5 rounded-full shrink-0 ${colors[status] ?? colors.unknown}`}
    />
  );
}

function StatusText({ status }: { status: string }) {
  const { t } = useTranslation();
  const colors: Record<string, string> = {
    ok: "text-green-600",
    invalid: "text-red-600",
    quota: "text-yellow-600",
    error: "text-red-500",
    unknown: "text-vault-muted",
  };
  const label =
    status === "ok" ? t("health.status.ok") :
    status === "invalid" ? t("health.status.invalid") :
    status === "quota" ? t("health.status.quota") :
    status === "error" ? t("health.status.error") :
    t("health.status.unknown");

  return (
    <span className={`text-sm ${colors[status] ?? colors.unknown}`}>
      {label}
    </span>
  );
}

export function HealthPage() {
  const { t } = useTranslation();
  const [summary, setSummary] = useState<HealthSummary | null>(null);
  const [results, setResults] = useState<KeyHealthResult[]>([]);
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    refresh();
  }, []);

  async function refresh() {
    const [s, r] = await Promise.all([health.summary(), health.results(100)]);
    setSummary(s);
    setResults(r);
  }

  async function handleCheckAll() {
    setChecking(true);
    setError("");
    try {
      await health.checkAll();
      await refresh();
    } catch (e: unknown) {
      if (e instanceof ApiError) {
        setError(e.status === 401
          ? t("health.errorVaultLocked")
          : e.detail);
      } else {
        setError(t("health.errorGeneric"));
      }
    } finally {
      setChecking(false);
    }
  }

  return (
    <div className="p-8 max-w-3xl">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-xl font-semibold text-vault-text">{t("health.title")}</h1>
          <p className="text-vault-muted text-sm">{t("health.subtitle")}</p>
        </div>
        <button
          className="btn-primary flex items-center gap-2"
          onClick={handleCheckAll}
          disabled={checking}
        >
          {checking ? (
            <>
              <span className="animate-spin">⟳</span> {t("health.checking")}
            </>
          ) : (
            <>
              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                  d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
              </svg>
              {t("health.runAll")}
            </>
          )}
        </button>
      </div>

      {/* Summary cards */}
      {summary && (
        <div className="grid grid-cols-3 gap-3 mb-6">
          <div className="card text-center">
            <div className="text-3xl font-bold text-green-600">{summary.healthy_keys}</div>
            <div className="text-xs text-vault-muted mt-1">{t("health.healthyKeys")}</div>
          </div>
          <div className="card text-center">
            <div className="text-3xl font-bold text-red-600">{summary.unhealthy_keys}</div>
            <div className="text-xs text-vault-muted mt-1">{t("health.unhealthyKeys")}</div>
          </div>
          <div className="card text-center">
            <div className="text-3xl font-bold text-vault-muted">{summary.unchecked_keys}</div>
            <div className="text-xs text-vault-muted mt-1">{t("health.uncheckedKeys")}</div>
          </div>
          <div className="card text-center">
            <div className="text-3xl font-bold text-vault-text">{summary.total_keys}</div>
            <div className="text-xs text-vault-muted mt-1">{t("health.totalKeys")}</div>
          </div>
          <div className="card text-center">
            <div className="text-3xl font-bold text-yellow-600">{summary.keys_expiring_soon}</div>
            <div className="text-xs text-vault-muted mt-1">{t("health.expiringSoon")}</div>
          </div>
          <div className="card text-center">
            <div className="text-3xl font-bold text-red-600">{summary.expired_keys}</div>
            <div className="text-xs text-vault-muted mt-1">{t("health.expired")}</div>
          </div>
        </div>
      )}

      {error && (
        <div className="alert-error text-sm mb-4">
          {error}
        </div>
      )}

      {/* Results list */}
      {results.length > 0 ? (
        <div className="card">
          <h2 className="text-sm font-medium text-vault-text mb-3">{t("health.recentResults")}</h2>
          <div className="space-y-2">
            {results.map((r) => (
              <div
                key={r.key_id}
                className="flex items-center gap-3 py-2 border-b border-vault-border last:border-0"
              >
                <StatusDot status={r.status} />
                <div className="flex-1 min-w-0">
                  <div className="text-sm text-vault-text font-medium truncate">{r.alias}</div>
                  <div className="text-xs text-vault-muted">{r.provider}</div>
                </div>
                <div className="shrink-0 text-right">
                  <StatusText status={r.status} />
                  {r.http_code && (
                    <div className="text-xs text-vault-muted">HTTP {r.http_code}</div>
                  )}
                  {r.status === "unknown" && (
                    <div className="text-[10px] text-yellow-500 mt-0.5">{t("health.noProbe")}</div>
                  )}
                </div>
                <div className="text-xs text-vault-muted shrink-0 w-28 text-right">
                  {r.checked_at ? new Date(r.checked_at).toLocaleTimeString() : "—"}
                </div>
              </div>
            ))}
          </div>
        </div>
      ) : (
        <div className="card text-center py-10">
          <p className="text-vault-muted">{t("health.noResults")}</p>
          <p className="text-xs text-vault-muted mt-1">{t("health.noResultsHint")}</p>
        </div>
      )}
    </div>
  );
}
