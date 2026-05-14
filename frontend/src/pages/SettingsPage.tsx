import { useEffect, useRef, useState } from "react";
import { vault, backup, keys as keysApi, tauriKeychain, ApiError } from "../lib/api";
import React from "react";
import { useTranslation } from "react-i18next";
import { LANGUAGES, setLanguage, type LangCode } from "../i18n";

interface Props {
  /** Callback to propagate the new auto-lock value up to App state. */
  onAutoLockChange?: (minutes: number) => void;
}

const LOCK_OPTION_VALUES = [5, 10, 15, 30, 60, 0];

export function SettingsPage({ onAutoLockChange }: Props = {}) {
  const { t, i18n } = useTranslation();
  // --- Change password ---
  const [oldPwd, setOldPwd] = useState("");
  const [newPwd, setNewPwd] = useState("");
  const [confirmPwd, setConfirmPwd] = useState("");
  const [pwdError, setPwdError] = useState("");
  const [pwdSuccess, setPwdSuccess] = useState(false);
  const [pwdLoading, setPwdLoading] = useState(false);

  // --- Auto-lock settings ---
  const [autoLockMinutes, setAutoLockMinutes] = useState<number>(15);
  const [lockSaving, setLockSaving] = useState(false);
  const [lockSaved, setLockSaved] = useState(false);

  // --- Backup / restore ---
  const [exportLoading, setExportLoading] = useState(false);
  const [csvExportLoading, setCsvExportLoading] = useState(false);
  const [importLoading, setImportLoading] = useState(false);
  const [importResult, setImportResult] = useState<{
    imported: number;
    skipped: number;
    errors: number;
  } | null>(null);
  const [importError, setImportError] = useState("");
  const fileInputRef = useRef<HTMLInputElement>(null);

  // --- .env bulk import ---
  const [envPreview, setEnvPreview] = useState<Array<{ alias: string; keyValue: string }>>([]);
  const [envProvider, setEnvProvider] = useState("Custom");
  const [envImporting, setEnvImporting] = useState(false);
  const [envResult, setEnvResult] = useState<{ imported: number; errors: number } | null>(null);
  const envFileRef = useRef<HTMLInputElement>(null);

  // --- CSV import ---
  const [csvLoading, setCsvLoading] = useState(false);
  const [csvResult, setCsvResult] = useState<{ imported: number; skipped: number; errors: number } | null>(null);
  const [csvError, setCsvError] = useState("");
  const [csvPreviewRows, setCsvPreviewRows] = useState<string[][]>([]);
  const [csvFile, setCsvFile] = useState<File | null>(null);
  const csvFileRef = useRef<HTMLInputElement>(null);

  // --- Touch ID ---
  const [bioAvailable, setBioAvailable] = useState(false);
  const [bioEnrolled, setBioEnrolled] = useState(false);
  const [bioLoading, setBioLoading] = useState(false);
  const [bioMsg, setBioMsg] = useState("");

  // Load current settings + biometric status on mount
  useEffect(() => {
    vault.getSettings().then((s) => setAutoLockMinutes(s.auto_lock_minutes)).catch(() => {});
    Promise.all([
      tauriKeychain.biometricAvailable(),
      vault.biometricStatus(),
    ]).then(([avail, status]) => {
      setBioAvailable(avail);
      setBioEnrolled(status.enrolled);
    }).catch(() => {});
  }, []);

  async function handleChangePassword(e: React.FormEvent) {
    e.preventDefault();
    setPwdError("");
    setPwdSuccess(false);
    if (newPwd !== confirmPwd) {
      setPwdError(t("settings.changePassword.errors.mismatch"));
      return;
    }
    if (newPwd.length < 8) {
      setPwdError(t("settings.changePassword.errors.tooShort"));
      return;
    }

    setPwdLoading(true);
    try {
      await vault.changePassword(oldPwd, newPwd);
      setPwdSuccess(true);
      setOldPwd("");
      setNewPwd("");
      setConfirmPwd("");
    } catch (err) {
      setPwdError(
        err instanceof ApiError && err.status === 401
          ? t("settings.changePassword.errors.wrongCurrent")
          : t("settings.changePassword.errors.failed")
      );
    } finally {
      setPwdLoading(false);
    }
  }

  async function handleAutoLockChange(value: number) {
    setAutoLockMinutes(value);
    setLockSaving(true);
    setLockSaved(false);
    try {
      await vault.patchSettings({ auto_lock_minutes: value });
      setLockSaved(true);
      setTimeout(() => setLockSaved(false), 2000);
      // Propagate to App → DashboardLayout → useIdleLock
      onAutoLockChange?.(value);
    } catch {
      // silently ignore — the local state still updated
    } finally {
      setLockSaving(false);
    }
  }

  async function handleExport() {
    setExportLoading(true);
    try {
      const json = await backup.exportAll();
      const blob = new Blob([json], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `accountmgmt_backup_${new Date().toISOString().slice(0, 10)}.json`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      alert(
        "Export failed: " + (err instanceof Error ? err.message : String(err))
      );
    } finally {
      setExportLoading(false);
    }
  }

  async function handleExportCsv() {
    setCsvExportLoading(true);
    try {
      const csv = await backup.exportCsv();
      const blob = new Blob([csv], { type: "text/csv" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `accountmgmt_keys_${new Date().toISOString().slice(0, 10)}.csv`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      alert("CSV export failed: " + (err instanceof Error ? err.message : String(err)));
    } finally {
      setCsvExportLoading(false);
    }
  }

  async function handleImport(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setImportLoading(true);
    setImportResult(null);
    setImportError("");
    try {
      const result = await backup.importFile(file);
      setImportResult(result);
    } catch (err) {
      setImportError(
        err instanceof ApiError ? err.detail : t("settings.backup.importFailed")
      );
    } finally {
      setImportLoading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  }

  /** Parse a .env file and return alias→value pairs. */
  function parseEnv(text: string): Array<{ alias: string; keyValue: string }> {
    return text
      .split("\n")
      .map((l) => l.trim())
      .filter((l) => l && !l.startsWith("#"))
      .flatMap((l) => {
        const eq = l.indexOf("=");
        if (eq < 1) return [];
        const alias = l.slice(0, eq).trim();
        const raw = l.slice(eq + 1).trim();
        // Strip surrounding quotes
        const keyValue = raw.replace(/^["']|["']$/g, "");
        // Skip obviously empty or placeholder values
        if (!keyValue || keyValue === "" || /^<.*>$/.test(keyValue)) return [];
        return [{ alias, keyValue }];
      });
  }

  function handleEnvFilePick(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = (ev) => {
      const text = ev.target?.result as string;
      setEnvPreview(parseEnv(text));
      setEnvResult(null);
    };
    reader.readAsText(file);
  }

  function handleCsvFilePick(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setCsvFile(file);
    setCsvResult(null);
    setCsvError("");
    const reader = new FileReader();
    reader.onload = (ev) => {
      const text = (ev.target?.result as string) || "";
      const lines = text.split("\n").filter((l) => l.trim());
      // Show first 6 rows (header + up to 5 data rows) as preview
      setCsvPreviewRows(lines.slice(0, 6).map((l) => l.split(",")));
    };
    reader.readAsText(file);
  }

  async function handleCsvImport() {
    if (!csvFile) return;
    setCsvLoading(true);
    setCsvResult(null);
    setCsvError("");
    try {
      const result = await backup.importCsv(csvFile);
      setCsvResult(result);
      setCsvFile(null);
      setCsvPreviewRows([]);
      if (csvFileRef.current) csvFileRef.current.value = "";
    } catch (err) {
      setCsvError(err instanceof ApiError ? err.detail : t("settings.csvImport.importFailed"));
    } finally {
      setCsvLoading(false);
    }
  }

  async function handleEnvImport() {
    if (envPreview.length === 0) return;
    setEnvImporting(true);
    setEnvResult(null);
    let imported = 0;
    let errors = 0;
    for (const { alias, keyValue } of envPreview) {
      try {
        await keysApi.create({
          alias,
          provider: envProvider || "Custom",
          key_value: keyValue,
        });
        imported++;
      } catch {
        errors++;
      }
    }
    setEnvImporting(false);
    setEnvPreview([]);
    if (envFileRef.current) envFileRef.current.value = "";
    setEnvResult({ imported, errors });
  }

  return (
    <div className="p-8 max-w-xl space-y-5">
      <h1 className="text-xl font-semibold text-vault-text">{t("settings.title")}</h1>

      {/* Change master password */}
      <div className="card">
        <h2 className="text-sm font-medium text-vault-text mb-1">
          {t("settings.changePassword.title")}
        </h2>
        <p className="text-xs text-vault-muted mb-4">
          {t("settings.changePassword.desc")}
        </p>
        <form onSubmit={handleChangePassword} className="space-y-3">
          <div>
            <label className="label">{t("settings.changePassword.currentPassword")}</label>
            <input
              className="input"
              type="password"
              value={oldPwd}
              onChange={(e) => setOldPwd(e.target.value)}
              required
            />
          </div>
          <div>
            <label className="label">{t("settings.changePassword.newPassword")}</label>
            <input
              className="input"
              type="password"
              value={newPwd}
              onChange={(e) => setNewPwd(e.target.value)}
              required
            />
          </div>
          <div>
            <label className="label">{t("settings.changePassword.confirmPassword")}</label>
            <input
              className="input"
              type="password"
              value={confirmPwd}
              onChange={(e) => setConfirmPwd(e.target.value)}
              required
            />
          </div>
          {pwdError && (
            <div className="alert-error text-sm">
              {pwdError}
            </div>
          )}
          {pwdSuccess && (
            <div className="p-3 rounded-lg bg-green-900/20 border border-green-800/40 text-green-600 text-sm">
              {t("settings.changePassword.success")}
            </div>
          )}
          <button
            type="submit"
            className="btn-primary"
            disabled={pwdLoading}
          >
            {pwdLoading ? t("settings.changePassword.submitting") : t("settings.changePassword.submit")}
          </button>
        </form>
      </div>

      {/* Backup & Restore */}
      <div className="card space-y-4">
        <h2 className="text-sm font-medium text-vault-text">
          {t("settings.backup.title")}
        </h2>
        <p className="text-xs text-vault-muted">
          {t("settings.backup.desc")}
        </p>

        {/* Export */}
        <div>
          <h3 className="text-xs font-medium text-vault-text mb-2">{t("settings.backup.export")}</h3>
          <div className="flex gap-2 flex-wrap">
            <button
              className="btn-primary text-sm"
              onClick={handleExport}
              disabled={exportLoading}
            >
              {exportLoading ? t("settings.backup.exporting") : t("settings.backup.exportButton")}
            </button>
            <button
              className="btn-ghost text-sm border border-vault-border"
              onClick={handleExportCsv}
              disabled={csvExportLoading}
            >
              {csvExportLoading ? t("settings.backup.exporting") : t("settings.backup.exportCsvButton")}
            </button>
          </div>
        </div>

        {/* Import */}
        <div className="pt-3 border-t border-vault-border">
          <h3 className="text-xs font-medium text-vault-text mb-2">{t("settings.backup.import")}</h3>
          <p className="text-xs text-vault-muted mb-3">
            {t("settings.backup.importDesc")}
          </p>
          <label className="btn-ghost text-sm border border-vault-border cursor-pointer">
            {importLoading ? t("settings.backup.importing") : t("settings.backup.importButton")}
            <input
              ref={fileInputRef}
              type="file"
              accept=".json"
              className="hidden"
              onChange={handleImport}
              disabled={importLoading}
            />
          </label>

          {importResult && (
            <div className="mt-3 alert-success text-sm">
              {t("settings.backup.importSuccess", { imported: importResult.imported, skipped: importResult.skipped })}
              {importResult.errors > 0 && (
                <span className="text-yellow-700">
                  {t("settings.backup.importErrors", { errors: importResult.errors })}
                </span>
              )}
            </div>
          )}
          {importError && (
            <div className="mt-3 alert-error text-sm">
              {importError}
            </div>
          )}
        </div>
      </div>

      {/* .env bulk import */}
      <div className="card space-y-4">
        <h2 className="text-sm font-medium text-vault-text">{t("settings.envImport.title")}</h2>
        <p className="text-xs text-vault-muted">
          {t("settings.envImport.desc")}
        </p>

        <div className="flex gap-3 items-end flex-wrap">
          <div className="flex-1 min-w-36">
            <label className="label">{t("settings.envImport.providerLabel")}</label>
            <input
              className="input text-sm"
              value={envProvider}
              onChange={(e) => setEnvProvider(e.target.value)}
              placeholder={t("settings.envImport.providerPlaceholder")}
            />
          </div>
          <label className="btn-ghost text-sm border border-vault-border cursor-pointer shrink-0">
            {t("settings.envImport.chooseFile")}
            <input
              ref={envFileRef}
              type="file"
              accept=".env,text/plain"
              className="hidden"
              onChange={handleEnvFilePick}
            />
          </label>
        </div>

        {envPreview.length > 0 && (
          <div>
            <p className="text-xs text-vault-muted mb-2">
              {t("settings.envImport.preview_other", { count: envPreview.length })}
            </p>
            <div className="max-h-40 overflow-y-auto space-y-1 rounded-lg border border-vault-border p-2 bg-vault-bg">
              {envPreview.map(({ alias }) => (
                <div key={alias} className="text-xs font-mono text-vault-text px-1">
                  {alias}
                </div>
              ))}
            </div>
            <button
              className="btn-primary text-sm mt-3"
              onClick={handleEnvImport}
              disabled={envImporting}
            >
              {envImporting
                ? t("settings.envImport.importing")
                : t("settings.envImport.importButton_other", { count: envPreview.length })}
            </button>
          </div>
        )}

        {envResult && (
          <div className="alert-success text-sm">
            {t("settings.backup.importSuccess", { imported: envResult.imported, skipped: 0 })}
            {envResult.errors > 0 && (
              <span className="text-yellow-700">
                {t("settings.backup.importErrors", { errors: envResult.errors })}
              </span>
            )}
          </div>
        )}
      </div>

      {/* CSV bulk import */}
      <div className="card space-y-4">
        <div>
          <h2 className="text-sm font-medium text-vault-text">{t("settings.csvImport.title")}</h2>
          <p className="text-xs text-vault-muted mt-1">{t("settings.csvImport.desc")}</p>
        </div>

        {/* Format guide */}
        <div className="rounded-lg bg-vault-bg border border-vault-border p-3 text-xs space-y-1.5">
          <p className="font-medium text-vault-text">{t("settings.csvImport.formatGuide")}</p>
          <code className="block font-mono text-vault-accent text-[11px] leading-relaxed">
            alias,provider,key_value,notes,tags,expires_on
          </code>
          <p className="text-vault-muted">
            {t("settings.csvImport.formatNote1")}{" "}
            <span className="text-vault-text font-medium">{t("settings.csvImport.formatAlias")}</span>{" "}
            {t("settings.csvImport.formatAnd")}{" "}
            <span className="text-vault-text font-medium">{t("settings.csvImport.formatProvider")}</span>{" "}
            {t("settings.csvImport.formatNote2")}{" "}
            <code className="font-mono">{t("settings.csvImport.formatTagsExample")}</code>).
          </p>
        </div>

        <div className="flex gap-3 items-center flex-wrap">
          <label className="btn-ghost text-sm border border-vault-border cursor-pointer shrink-0">
            {t("settings.csvImport.chooseFile")}
            <input
              ref={csvFileRef}
              type="file"
              accept=".csv,text/csv,text/plain"
              className="hidden"
              onChange={handleCsvFilePick}
              disabled={csvLoading}
            />
          </label>
          {csvFile && (
            <span className="text-xs text-vault-muted truncate max-w-[200px]">{csvFile.name}</span>
          )}
        </div>

        {/* Preview table */}
        {csvPreviewRows.length > 0 && (
          <div>
            <p className="text-xs text-vault-muted mb-2">
              {t("settings.csvImport.previewTitle", { count: Math.min(csvPreviewRows.length - 1, 5) })}
            </p>
            <div className="overflow-x-auto rounded-lg border border-vault-border">
              <table className="text-xs w-full">
                <thead>
                  <tr className="bg-slate-50 border-b border-vault-border">
                    {csvPreviewRows[0].map((h, i) => (
                      <th key={i} className="px-3 py-2 text-left font-medium text-vault-text whitespace-nowrap">
                        {h.trim()}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {csvPreviewRows.slice(1).map((row, ri) => (
                    <tr key={ri} className="border-b border-vault-border/50 last:border-0">
                      {row.map((cell, ci) => (
                        <td key={ci} className="px-3 py-1.5 text-vault-muted truncate max-w-[160px]">
                          {cell.trim() || <span className="italic opacity-40">—</span>}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <button
              className="btn-primary text-sm mt-3"
              onClick={handleCsvImport}
              disabled={csvLoading}
            >
              {csvLoading ? t("settings.csvImport.importing") : t("settings.csvImport.importButton")}
            </button>
          </div>
        )}

        {csvResult && (
          <div className="alert-success text-sm">
            {t("settings.csvImport.success", { imported: csvResult.imported, skipped: csvResult.skipped })}
            {csvResult.errors > 0 && (
              <span className="text-yellow-700">
                {t("settings.csvImport.successErrors", { errors: csvResult.errors })}
              </span>
            )}
          </div>
        )}
        {csvError && (
          <div className="alert-error text-sm">
            {csvError}
          </div>
        )}
      </div>

      {/* Security settings */}
      <div className="card space-y-4">
        <h2 className="text-sm font-medium text-vault-text">{t("settings.security.title")}</h2>

        {/* Auto-lock */}
        <div className="flex items-center justify-between">
          <div>
            <div className="text-xs font-medium text-vault-text">
              {t("settings.security.autoLock")}
            </div>
            <div className="text-xs text-vault-muted mt-0.5">
              {t("settings.security.autoLockDesc")}
            </div>
          </div>
          <div className="flex items-center gap-2">
            <select
              className="input text-xs py-1.5 px-2 w-36"
              value={autoLockMinutes}
              onChange={(e) => handleAutoLockChange(Number(e.target.value))}
              disabled={lockSaving}
            >
              {LOCK_OPTION_VALUES.map((v) => (
                <option key={v} value={v}>
                  {t(`settings.security.lockOptions.${v}`)}
                </option>
              ))}
            </select>
            {lockSaved && (
              <span className="text-xs text-green-600">✓</span>
            )}
          </div>
        </div>

        {/* Touch ID unlock — only shown on macOS with Touch ID hardware */}
        {bioAvailable && (
          <div className="flex items-center justify-between">
            <div>
              <div className="text-xs font-medium text-vault-text">
                {t("settings.security.touchId")}
              </div>
              <div className="text-xs text-vault-muted mt-0.5">
                {bioEnrolled
                  ? t("settings.security.touchIdEnabled")
                  : t("settings.security.touchIdDisabled")}
              </div>
            </div>
            <div className="flex items-center gap-2">
              {bioEnrolled ? (
                <button
                  type="button"
                  className="btn-secondary text-xs py-1.5 px-3"
                  disabled={bioLoading}
                  onClick={async () => {
                    setBioMsg("");
                    setBioLoading(true);
                    try {
                      await vault.disableBiometric();
                      await tauriKeychain.deleteSecret();
                      setBioEnrolled(false);
                      setBioMsg(t("settings.security.touchIdDisabledMsg"));
                    } catch {
                      setBioMsg("Failed to disable Touch ID.");
                    } finally {
                      setBioLoading(false);
                    }
                  }}
                >
                  {bioLoading ? "…" : t("settings.security.touchIdDisabling")}
                </button>
              ) : (
                <button
                  type="button"
                  className="btn-primary text-xs py-1.5 px-3"
                  disabled={bioLoading}
                  onClick={async () => {
                    setBioMsg("");
                    setBioLoading(true);
                    try {
                      // Verify Touch ID works before enabling
                      await tauriKeychain.authenticate(
                        "Enable Touch ID unlock for AccountManagement"
                      );
                      // Backend generates nonce + wraps master key
                      const { nonce_hex } = await vault.setupBiometric();
                      // Store nonce in macOS Keychain
                      await tauriKeychain.storeSecret(nonce_hex);
                      setBioEnrolled(true);
                      setBioMsg(t("settings.security.touchIdEnabledMsg"));
                    } catch (err) {
                      const msg = err instanceof Error ? err.message : "Failed";
                      if (!msg.toLowerCase().includes("cancel")) {
                        setBioMsg(`Failed to enable Touch ID: ${msg}`);
                      }
                    } finally {
                      setBioLoading(false);
                    }
                  }}
                >
                  {bioLoading ? "…" : t("settings.security.touchIdEnabling")}
                </button>
              )}
            </div>
          </div>
        )}

        {bioMsg && (
          <div className={`text-xs ${bioMsg.includes("Failed") ? "text-red-600" : "text-green-600"}`}>
            {bioMsg}
          </div>
        )}

        <div className="flex justify-between text-xs text-vault-muted">
          <span>{t("settings.security.clipboardClear")}</span>
          <span className="text-vault-text">{t("settings.security.clipboardClearValue")}</span>
        </div>
      </div>

      {/* Language */}
      <div className="card space-y-3">
        <div>
          <h2 className="text-sm font-medium text-vault-text">{t("settings.language.title")}</h2>
          <p className="text-xs text-vault-muted mt-0.5">{t("settings.language.desc")}</p>
        </div>
        <div className="flex gap-2">
          {LANGUAGES.map((lang) => (
            <button
              key={lang.code}
              onClick={() => setLanguage(lang.code as LangCode)}
              className={`flex items-center gap-2 px-4 py-2 rounded-lg border text-sm font-medium transition-all ${
                i18n.language === lang.code
                  ? "border-vault-primary bg-vault-stone text-vault-text"
                  : "border-vault-border text-vault-muted hover:text-vault-text hover:border-vault-hairline"
              }`}
            >
              <span className="text-base">{lang.flag}</span>
              <span>{lang.label}</span>
            </button>
          ))}
        </div>
      </div>

      {/* About */}
      <div className="card">
        <h2 className="text-sm font-medium text-vault-text mb-2">{t("settings.about.title")}</h2>
        <div className="text-xs text-vault-muted space-y-1">
          <div className="flex justify-between">
            <span>{t("settings.about.version")}</span>
            <span>M5 v0.1.0</span>
          </div>
          <div className="flex justify-between">
            <span>{t("settings.about.encryption")}</span>
            <span>AES-256-GCM</span>
          </div>
          <div className="flex justify-between">
            <span>{t("settings.about.database")}</span>
            <span>SQLCipher 4</span>
          </div>
          <div className="flex justify-between">
            <span>{t("settings.about.kdf")}</span>
            <span>Argon2id (m=64MiB, t=3, p=4)</span>
          </div>
          <div className="flex justify-between">
            <span>{t("settings.about.masterKey")}</span>
            <span>256-bit CSPRNG + HKDF-SHA256</span>
          </div>
        </div>
      </div>
    </div>
  );
}
