import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { keys as keysApi, categories as catsApi, tags as tagsApi, type ApiKey, type Category } from "../lib/api";

function StatusBadge({ status }: { status: string | null }) {
  const { t } = useTranslation();
  if (!status || status === "unknown") return <span className="badge badge-indigo">{t("keyList.status.unknown")}</span>;
  if (status === "ok") return <span className="badge badge-green">{t("keyList.status.active")}</span>;
  return <span className="badge badge-red">{t("keyList.status.error")}</span>;
}

function ExpiryBadge({ expiresOn }: { expiresOn: string | null }) {
  const { t } = useTranslation();
  if (!expiresOn) return null;
  const expiry = new Date(expiresOn);
  const today = new Date();
  const daysLeft = Math.ceil((expiry.getTime() - today.getTime()) / (1000 * 60 * 60 * 24));
  if (daysLeft < 0) return <span className="badge badge-red">{t("keyList.expiry.expired")}</span>;
  if (daysLeft <= 30) return <span className="badge badge-yellow">{t("keyList.expiry.expiresSoon", { days: daysLeft })}</span>;
  return <span className="text-vault-muted text-xs">{expiresOn}</span>;
}

function EmptyState() {
  const { t } = useTranslation();
  const navigate = useNavigate();

  return (
    <div className="max-w-2xl">
      <div className="text-center py-10 mb-6">
        <div className="inline-flex items-center justify-center w-14 h-14 rounded-cohere-card bg-vault-primary mb-4">
          <svg className="w-7 h-7 text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5}
              d="M15 7a2 2 0 012 2m4 0a6 6 0 01-7.743 5.743L11 17H9v2H7v2H4a1 1 0 01-1-1v-2.586a1 1 0 01.293-.707l5.964-5.964A6 6 0 1121 9z" />
          </svg>
        </div>
        <h2 className="text-lg font-semibold text-vault-text">{t("keyList.empty.title")}</h2>
        <p className="text-vault-muted text-sm mt-1">{t("keyList.empty.subtitle")}</p>
      </div>

      <div className="grid grid-cols-2 gap-3">
        <Link to="/dashboard/keys/new"
          className="card hover:border-vault-hairline hover:bg-vault-stone/30 transition-all group cursor-pointer">
          <div className="flex items-start gap-3">
            <div className="w-9 h-9 rounded-cohere-card bg-vault-stone flex items-center justify-center flex-shrink-0 group-hover:bg-vault-hairline transition-colors">
              <svg className="w-5 h-5 text-vault-text" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4v16m8-8H4" />
              </svg>
            </div>
            <div>
              <p className="text-sm font-medium text-vault-text">{t("keyList.empty.addManually")}</p>
              <p className="text-xs text-vault-muted mt-0.5 leading-relaxed">{t("keyList.empty.addManuallyDesc")}</p>
            </div>
          </div>
        </Link>

        <button className="card hover:border-vault-hairline hover:bg-vault-stone/30 transition-all group cursor-pointer text-left"
          onClick={() => navigate("/dashboard/settings")}>
          <div className="flex items-start gap-3">
            <div className="w-9 h-9 rounded-lg bg-green-500/15 flex items-center justify-center flex-shrink-0 group-hover:bg-green-500/25 transition-colors">
              <svg className="w-5 h-5 text-green-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                  d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
              </svg>
            </div>
            <div>
              <p className="text-sm font-medium text-vault-text">{t("keyList.empty.importEnv")}</p>
              <p className="text-xs text-vault-muted mt-0.5 leading-relaxed">{t("keyList.empty.importEnvDesc")}</p>
            </div>
          </div>
        </button>

        <button className="card hover:border-vault-hairline hover:bg-vault-stone/30 transition-all group cursor-pointer text-left"
          onClick={() => navigate("/dashboard/settings")}>
          <div className="flex items-start gap-3">
            <div className="w-9 h-9 rounded-lg bg-blue-500/15 flex items-center justify-center flex-shrink-0 group-hover:bg-blue-500/25 transition-colors">
              <svg className="w-5 h-5 text-blue-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                  d="M3 10h18M3 14h18m-9-4v8m-7 0h14a2 2 0 002-2V8a2 2 0 00-2-2H5a2 2 0 00-2 2v8a2 2 0 002 2z" />
              </svg>
            </div>
            <div>
              <p className="text-sm font-medium text-vault-text">{t("keyList.empty.importCsv")}</p>
              <p className="text-xs text-vault-muted mt-0.5 leading-relaxed">{t("keyList.empty.importCsvDesc")}</p>
            </div>
          </div>
        </button>

        <button className="card hover:border-vault-hairline hover:bg-vault-stone/30 transition-all group cursor-pointer text-left"
          onClick={() => navigate("/dashboard/settings")}>
          <div className="flex items-start gap-3">
            <div className="w-9 h-9 rounded-lg bg-purple-500/15 flex items-center justify-center flex-shrink-0 group-hover:bg-purple-500/25 transition-colors">
              <svg className="w-5 h-5 text-purple-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                  d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-8l-4-4m0 0L8 8m4-4v12" />
              </svg>
            </div>
            <div>
              <p className="text-sm font-medium text-vault-text">{t("keyList.empty.restoreBackup")}</p>
              <p className="text-xs text-vault-muted mt-0.5 leading-relaxed">{t("keyList.empty.restoreBackupDesc")}</p>
            </div>
          </div>
        </button>
      </div>

      <div className="mt-5 flex gap-2 p-3 rounded-cohere-card bg-vault-stone border border-vault-hairline text-xs text-vault-muted">
        <svg className="w-4 h-4 text-vault-accent flex-shrink-0 mt-0.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5}
            d="M11.25 11.25l.041-.02a.75.75 0 011.063.852l-.708 2.836a.75.75 0 001.063.853l.041-.021M21 12a9 9 0 11-18 0 9 9 0 0118 0zm-9-3.75h.008v.008H12V8.25z" />
        </svg>
        <p>
          <strong className="text-vault-text">Tip：</strong>
          {t("keyList.empty.tip")}{" "}
          <button className="text-vault-accent underline underline-offset-2"
            onClick={() => navigate("/dashboard/mcp-tokens")}>
            {t("keyList.empty.mcpAccess")}
          </button>
          {" "}{t("keyList.empty.tipCont")}
        </p>
      </div>
    </div>
  );
}

export function KeyListPage() {
  const { t } = useTranslation();
  const [apiKeys, setApiKeys] = useState<ApiKey[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [allTags, setAllTags] = useState<string[]>([]);
  const [selectedCat, setSelectedCat] = useState<number | null>(null);
  const [selectedTag, setSelectedTag] = useState<string>("");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    tagsApi.list().then(setAllTags).catch(() => {});
  }, []);

  useEffect(() => {
    setLoading(true);
    const params: { category_id?: number; tag?: string } = {};
    if (selectedCat !== null) params.category_id = selectedCat;
    if (selectedTag) params.tag = selectedTag;
    Promise.all([keysApi.list(params), catsApi.list()])
      .then(([k, c]) => { setApiKeys(k); setCategories(c); })
      .finally(() => setLoading(false));
  }, [selectedCat, selectedTag]);

  const filtered = apiKeys.filter(
    (k) =>
      k.alias.toLowerCase().includes(search.toLowerCase()) ||
      k.provider.toLowerCase().includes(search.toLowerCase()) ||
      k.tags.some((t) => t.toLowerCase().includes(search.toLowerCase()))
  );

  const isFiltered = search || selectedCat !== null || selectedTag;

  return (
    <div className="p-8">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-xl font-semibold text-vault-text">{t("keyList.title")}</h1>
          <p className="text-vault-muted text-sm">
            {t("keyList.keysStored_other", { count: apiKeys.length })}
          </p>
        </div>
        <Link to="/dashboard/keys/new" className="btn-primary flex items-center gap-2">
          <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4v16m8-8H4" />
          </svg>
          {t("keyList.addKey")}
        </Link>
      </div>

      {/* Filters — only show when there's content */}
      {(apiKeys.length > 0 || isFiltered) && (
        <div className="flex gap-3 mb-5 flex-wrap">
          <input
            className="input max-w-sm"
            type="search"
            placeholder={t("keyList.searchPlaceholder")}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <select
            className="input w-auto"
            value={selectedCat ?? ""}
            onChange={(e) => setSelectedCat(e.target.value ? Number(e.target.value) : null)}
          >
            <option value="">{t("keyList.allCategories")}</option>
            {categories.map((c) => (
              <option key={c.id} value={c.id}>{c.name}</option>
            ))}
          </select>
          {allTags.length > 0 && (
            <select
              className="input w-auto"
              value={selectedTag}
              onChange={(e) => setSelectedTag(e.target.value)}
            >
              <option value="">{t("keyList.allTags")}</option>
              {allTags.map((tag) => (
                <option key={tag} value={tag}>{tag}</option>
              ))}
            </select>
          )}
          {isFiltered && (
            <button
              className="btn-ghost text-xs border border-vault-border"
              onClick={() => { setSelectedCat(null); setSelectedTag(""); setSearch(""); }}
            >
              {t("common.clearFilters")}
            </button>
          )}
        </div>
      )}

      {loading ? (
        <div className="text-vault-muted animate-pulse py-8 text-center">{t("common.loading")}</div>
      ) : filtered.length === 0 && !isFiltered ? (
        <EmptyState />
      ) : filtered.length === 0 ? (
        <div className="card text-center py-12">
          <p className="text-vault-muted text-sm">{t("keyList.noResults")}</p>
          <button
            className="btn-ghost text-xs border border-vault-border mt-3"
            onClick={() => { setSelectedCat(null); setSelectedTag(""); setSearch(""); }}
          >
            {t("common.clearFilters")}
          </button>
        </div>
      ) : (
        <div className="space-y-2">
          {filtered.map((key) => {
            const exp = key.expires_on ? (() => {
              const d = Math.ceil((new Date(key.expires_on).getTime() - Date.now()) / 86400000);
              return d < 0 ? "expired" : d <= 30 ? "warning" : "ok";
            })() : null;
            return (
            <Link
              key={key.id}
              to={`/dashboard/keys/${key.id}`}
              className={`card flex items-center gap-4 transition-colors group ${
                exp === "expired"
                  ? "border-red-200 bg-red-50/40 hover:border-red-300"
                  : exp === "warning"
                  ? "border-yellow-200 bg-yellow-50/30 hover:border-yellow-300"
                  : "hover:border-vault-hairline hover:bg-vault-stone/30"
              }`}
            >
              <div className="w-10 h-10 rounded-cohere-card bg-vault-stone flex items-center justify-center shrink-0">
                <span className="text-vault-text font-semibold text-sm">
                  {key.provider.slice(0, 2).toUpperCase()}
                </span>
              </div>
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2">
                  <span className="text-vault-text font-medium truncate">{key.alias}</span>
                  {!key.is_active && (
                    <span className="badge bg-vault-border text-vault-muted">{t("keyList.status.inactive")}</span>
                  )}
                </div>
                <div className="flex items-center gap-2 mt-0.5">
                  <span className="text-vault-muted text-sm">{key.provider}</span>
                  {key.key_prefix && (
                    <span className="font-mono text-xs text-vault-muted">
                      {key.key_prefix}…{key.key_suffix ?? ""}
                    </span>
                  )}
                </div>
                {key.tags.length > 0 && (
                  <div className="flex flex-wrap gap-1 mt-1.5">
                    {key.tags.map((tag) => (
                      <span key={tag} className="badge-indigo">{tag}</span>
                    ))}
                  </div>
                )}
              </div>
              <div className="shrink-0 flex flex-col items-end gap-1.5">
                <StatusBadge status={key.last_status} />
                <ExpiryBadge expiresOn={key.expires_on} />
              </div>
              <svg className="w-4 h-4 text-vault-hairline group-hover:text-vault-muted transition-colors shrink-0"
                fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
              </svg>
            </Link>
            );
          })}
        </div>
      )}
    </div>
  );
}
