/**
 * MCP Access Tokens page.
 *
 * Lets the user create named tokens for AI agent integrations (Claude Desktop,
 * OpenClaw, custom scripts, etc.) and revoke them individually.
 *
 * Security note: the plaintext token is shown ONCE on creation. The backend
 * only stores the SHA-256 hash; the token can never be recovered after this
 * dialog is dismissed.
 */

import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { mcpTokens, McpToken, McpTokenCreated } from "../lib/api";

// ─── helpers ────────────────────────────────────────────────────────────────

function relativeTime(iso: string): string {
  const diff = Date.now() - new Date(iso).getTime();
  const mins = Math.floor(diff / 60_000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  return `${Math.floor(hrs / 24)}d ago`;
}

// ─── new-token dialog ────────────────────────────────────────────────────────

interface NewTokenDialogProps {
  onCreated: (token: McpTokenCreated) => void;
  onClose: () => void;
}

function NewTokenDialog({ onCreated, onClose }: NewTokenDialogProps) {
  const { t } = useTranslation();
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const created = await mcpTokens.create(name.trim(), desc.trim() || undefined);
      onCreated(created);
    } catch {
      setError(t("mcp.newDialog.error"));
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50">
      <div className="w-full max-w-md bg-vault-surface border border-vault-border rounded-2xl p-6 shadow-xl">
        <h3 className="text-base font-semibold text-vault-text mb-1">{t("mcp.newDialog.title")}</h3>
        <p className="text-xs text-vault-muted mb-4">{t("mcp.newDialog.subtitle")}</p>
        <form onSubmit={handleCreate} className="space-y-3">
          <div>
            <label className="label">{t("mcp.newDialog.clientName")}</label>
            <input
              className="input"
              placeholder={t("mcp.newDialog.clientNamePlaceholder")}
              value={name}
              onChange={(e) => setName(e.target.value)}
              autoFocus
              required
            />
          </div>
          <div>
            <label className="label">{t("mcp.newDialog.description")}</label>
            <input
              className="input"
              placeholder={t("mcp.newDialog.descriptionPlaceholder")}
              value={desc}
              onChange={(e) => setDesc(e.target.value)}
            />
          </div>
          {error && (
            <div className="alert-error text-xs">
              {error}
            </div>
          )}
          <div className="flex gap-2 pt-1">
            <button type="button" className="btn-secondary flex-1" onClick={onClose}>
              {t("common.cancel")}
            </button>
            <button
              type="submit"
              className="btn-primary flex-1"
              disabled={loading || !name.trim()}
            >
              {loading ? t("mcp.newDialog.creating") : t("mcp.newDialog.create")}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ─── token-reveal dialog ─────────────────────────────────────────────────────

interface TokenRevealDialogProps {
  created: McpTokenCreated;
  onClose: () => void;
}

function TokenRevealDialog({ created, onClose }: TokenRevealDialogProps) {
  const [copied, setCopied] = useState(false);

  async function handleCopy() {
    await navigator.clipboard.writeText(created.token);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50">
      <div className="w-full max-w-lg bg-vault-surface border border-vault-border rounded-2xl p-6 shadow-xl">
        <div className="flex items-start gap-3 mb-4">
          {/* Warning icon */}
          <div className="mt-0.5 flex-shrink-0 w-8 h-8 rounded-full bg-yellow-100 flex items-center justify-center">
            <svg className="w-4 h-4 text-yellow-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                d="M12 9v3.75m-9.303 3.376c-.866 1.5.217 3.374 1.948 3.374h14.71c1.73 0 2.813-1.874 1.948-3.374L13.949 3.378c-.866-1.5-3.032-1.5-3.898 0L2.697 16.126zM12 15.75h.007v.008H12v-.008z" />
            </svg>
          </div>
          <div>
            <h3 className="text-base font-semibold text-vault-text">
              Copy your token now
            </h3>
            <p className="text-xs text-vault-muted mt-0.5">
              This token will <span className="text-yellow-600 font-medium">never be shown again</span>.
              Store it in your MCP config file or environment variable.
            </p>
          </div>
        </div>

        {/* Token display */}
        <div className="bg-vault-bg rounded-lg border border-vault-border p-3 mb-4">
          <p className="text-xs text-vault-muted mb-1 font-mono">Token for «{created.client_name}»</p>
          <div className="flex items-center gap-2">
            <code className="flex-1 text-xs text-green-600 font-mono break-all select-all">
              {created.token}
            </code>
            <button
              type="button"
              className="flex-shrink-0 btn-secondary text-xs py-1 px-2"
              onClick={handleCopy}
            >
              {copied ? "✓ Copied" : "Copy"}
            </button>
          </div>
        </div>

        {/* Setup instructions */}
        <div className="bg-vault-bg rounded-lg border border-vault-border p-3 mb-4 text-xs text-vault-muted space-y-2">
          <p className="font-medium text-vault-text">How to use</p>
          <p><span className="text-vault-text">Env var:</span> set <code className="text-vault-accent">ACCOUNTMGMT_MCP_TOKEN</code></p>
          <p><span className="text-vault-text">Config file:</span> write the token to
            <code className="text-vault-accent ml-1">~/.config/accountmgmt/mcp_token</code> (mode 0600)</p>
        </div>

        <button type="button" className="btn-primary w-full" onClick={onClose}>
          I've saved the token — close
        </button>
      </div>
    </div>
  );
}

// ─── main page ───────────────────────────────────────────────────────────────

export function McpTokensPage() {
  const { t } = useTranslation();
  const [tokens, setTokens] = useState<McpToken[]>([]);
  const [loading, setLoading] = useState(true);
  const [showNew, setShowNew] = useState(false);
  const [newToken, setNewToken] = useState<McpTokenCreated | null>(null);

  async function loadTokens() {
    try {
      setTokens(await mcpTokens.list());
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { loadTokens(); }, []);

  async function handleToggle(token: McpToken) {
    await mcpTokens.patch(token.id, { is_active: !token.is_active });
    setTokens((prev) =>
      prev.map((t) => (t.id === token.id ? { ...t, is_active: !t.is_active } : t))
    );
  }

  async function handleDelete(id: number) {
    if (!confirm(t("keyDetail.deleteConfirm"))) return;
    await mcpTokens.delete(id);
    setTokens((prev) => prev.filter((t) => t.id !== id));
  }

  function handleCreated(token: McpTokenCreated) {
    setShowNew(false);
    setNewToken(token);
    setTokens((prev) => [token, ...prev]);
  }

  return (
    <div className="p-8 max-w-2xl">
      {/* Dialogs */}
      {showNew && (
        <NewTokenDialog onCreated={handleCreated} onClose={() => setShowNew(false)} />
      )}
      {newToken && (
        <TokenRevealDialog created={newToken} onClose={() => setNewToken(null)} />
      )}

      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-xl font-semibold text-vault-text">{t("mcp.title")}</h1>
          <p className="text-sm text-vault-muted mt-0.5">{t("mcp.subtitle")}</p>
        </div>
        <button
          type="button"
          className="btn-primary text-sm"
          onClick={() => setShowNew(true)}
        >
          {t("mcp.newToken")}
        </button>
      </div>

      {/* Info banner */}
      <div className="card mb-5 bg-blue-50 border-blue-200">
        <div className="flex gap-3 text-xs text-blue-700">
          <svg className="w-4 h-4 mt-0.5 flex-shrink-0 text-blue-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5}
              d="M11.25 11.25l.041-.02a.75.75 0 011.063.852l-.708 2.836a.75.75 0 001.063.853l.041-.021M21 12a9 9 0 11-18 0 9 9 0 0118 0zm-9-3.75h.008v.008H12V8.25z" />
          </svg>
          <p>
            MCP tokens grant <strong className="text-blue-800">read-only metadata</strong> access
            (alias, provider, tags, health status). Plaintext API key values are
            never exposed through the MCP bridge.
            {tokens.filter((t) => t.is_active).length === 0 && (
              <span className="text-yellow-600 ml-1">
                ⚠ No active tokens — MCP access is unrestricted.
                Create a token to enforce authentication.
              </span>
            )}
          </p>
        </div>
      </div>

      {/* Token list */}
      {loading ? (
        <div className="text-center py-10 text-vault-muted text-sm">{t("common.loading")}</div>
      ) : tokens.length === 0 ? (
        <div className="card text-center py-10">
          <p className="text-vault-muted text-sm">{t("mcp.noTokens")}</p>
          <p className="text-vault-muted text-xs mt-1">{t("mcp.noTokensDesc")}</p>
        </div>
      ) : (
        <div className="space-y-2">
          {tokens.map((token) => (
            <div
              key={token.id}
              className={`card flex items-center gap-4 transition-opacity ${
                token.is_active ? "" : "opacity-50"
              }`}
            >
              {/* Status dot */}
              <div
                className={`flex-shrink-0 w-2 h-2 rounded-full ${
                  token.is_active ? "bg-green-400" : "bg-vault-muted"
                }`}
              />

              {/* Info */}
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2">
                  <span className="text-sm font-medium text-vault-text truncate">
                    {token.client_name}
                  </span>
                  {!token.is_active && (
                    <span className="text-[10px] px-1.5 py-0.5 rounded bg-vault-border text-vault-muted uppercase tracking-wide">
                      disabled
                    </span>
                  )}
                </div>
                {token.description && (
                  <div className="text-xs text-vault-muted truncate mt-0.5">
                    {token.description}
                  </div>
                )}
                <div className="flex gap-3 text-xs text-vault-muted mt-1">
                  <span>Created {relativeTime(token.created_at)}</span>
                  {token.last_used_at ? (
                    <span>Last used {relativeTime(token.last_used_at)}</span>
                  ) : (
                    <span className="italic">Never used</span>
                  )}
                </div>
              </div>

              {/* Actions */}
              <div className="flex items-center gap-2 flex-shrink-0">
                <button
                  type="button"
                  className="btn-secondary text-xs py-1 px-2.5"
                  onClick={() => handleToggle(token)}
                >
                  {token.is_active ? t("common.disable") : t("common.enable")}
                </button>
                <button
                  type="button"
                  className="text-xs py-1 px-2.5 rounded-lg border border-red-800/40 bg-red-900/20 text-red-600 hover:bg-red-900/40 transition-colors"
                  onClick={() => handleDelete(token.id)}
                >
                  {t("common.revoke")}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
