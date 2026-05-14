import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import {
  keys as keysApi,
  categories as catsApi,
  fields as fieldsApi,
  type ApiKey,
  type Category,
  type KeyField,
  type FieldType,
  ApiError,
} from "../lib/api";

const FIELD_TYPES: { value: FieldType; label: string }[] = [
  { value: "text", label: "Text" },
  { value: "number", label: "Number" },
  { value: "url", label: "URL" },
  { value: "date", label: "Date" },
  { value: "boolean", label: "Boolean" },
  { value: "select", label: "Select" },
];

const CLIPBOARD_CLEAR_SECONDS = 30;

// ---------------------------------------------------------------------------
// View mode
// ---------------------------------------------------------------------------

// ---------------------------------------------------------------------------
// Custom fields section (shared between View and Edit)
// ---------------------------------------------------------------------------

function FieldValueInput({ type, value, onChange, placeholder, className }: {
  type: FieldType; value: string; onChange: (v: string) => void;
  placeholder?: string; className?: string;
}) {
  if (type === "boolean") {
    return (
      <select className={className} value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">—</option>
        <option value="true">true</option>
        <option value="false">false</option>
      </select>
    );
  }
  const inputType = type === "number" ? "number" : type === "date" ? "date" : type === "url" ? "url" : "text";
  return (
    <input
      className={className}
      type={inputType}
      value={value}
      placeholder={placeholder}
      onChange={(e) => onChange(e.target.value)}
    />
  );
}

function FieldValueDisplay({ field }: { field: KeyField }) {
  const v = field.value_plain ?? "—";
  if (field.field_type === "url" && v !== "—") {
    return <a href={v} target="_blank" rel="noreferrer" className="text-xs text-vault-accent hover:underline truncate">{v}</a>;
  }
  if (field.field_type === "boolean") {
    return <span className={`text-xs font-mono ${v === "true" ? "text-green-600" : v === "false" ? "text-red-500" : "text-vault-muted"}`}>{v}</span>;
  }
  return <span className="text-xs font-mono text-vault-text flex-1 truncate">{v}</span>;
}

function CustomFieldsSection({ keyId }: { keyId: number }) {
  const { t } = useTranslation();
  const [fieldsList, setFieldsList] = useState<KeyField[]>([]);
  const [newName, setNewName] = useState("");
  const [newValue, setNewValue] = useState("");
  const [newType, setNewType] = useState<FieldType>("text");
  const [adding, setAdding] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editName, setEditName] = useState("");
  const [editValue, setEditValue] = useState("");
  const [editType, setEditType] = useState<FieldType>("text");
  const [fetchError, setFetchError] = useState(false);

  useEffect(() => {
    setFetchError(false);
    fieldsApi.list(keyId).then(setFieldsList).catch(() => setFetchError(true));
  }, [keyId]);

  async function handleAdd() {
    if (!newName.trim()) return;
    const f = await fieldsApi.create(keyId, { field_name: newName.trim(), value_plain: newValue, field_type: newType });
    setFieldsList((prev) => [...prev, f]);
    setNewName(""); setNewValue(""); setNewType("text"); setAdding(false);
  }

  async function handleSaveEdit(f: KeyField) {
    const updated = await fieldsApi.update(keyId, f.id, { field_name: editName.trim(), value_plain: editValue, field_type: editType });
    setFieldsList((prev) => prev.map((x) => (x.id === f.id ? updated : x)));
    setEditingId(null);
  }

  async function handleDelete(fieldId: number) {
    await fieldsApi.delete(keyId, fieldId);
    setFieldsList((prev) => prev.filter((x) => x.id !== fieldId));
  }

  return (
    <div className="pt-2 border-t border-vault-border">
      <div className="flex items-center justify-between mb-2">
        <label className="label mb-0">{t("keyDetail.customFields")}</label>
        {!adding && (
          <button className="text-xs text-vault-accent hover:underline" onClick={() => setAdding(true)}>
            + {t("keyDetail.addField")}
          </button>
        )}
      </div>

      {fetchError && (
        <p className="text-xs text-vault-danger">⚠ {t("keyDetail.fieldsLoadError")}</p>
      )}
      {!fetchError && fieldsList.length === 0 && !adding && (
        <p className="text-xs text-vault-muted">{t("keyDetail.noFields")}</p>
      )}

      <div className="space-y-2">
        {fieldsList.map((f) =>
          editingId === f.id ? (
            <div key={f.id} className="flex gap-2 items-center flex-wrap">
              <input className="input text-xs py-1.5 w-32" value={editName} onChange={(e) => setEditName(e.target.value)} />
              <select className="input text-xs py-1.5 w-24" value={editType} onChange={(e) => setEditType(e.target.value as FieldType)}>
                {FIELD_TYPES.map((ft) => <option key={ft.value} value={ft.value}>{ft.label}</option>)}
              </select>
              <FieldValueInput type={editType} value={editValue} onChange={setEditValue} className="input text-xs py-1.5 flex-1 min-w-0 font-mono" />
              <button className="btn-primary text-xs px-3 py-1.5" onClick={() => handleSaveEdit(f)}>{t("common.save")}</button>
              <button className="btn-ghost text-xs" onClick={() => setEditingId(null)}>{t("common.cancel")}</button>
            </div>
          ) : (
            <div key={f.id} className="flex items-center gap-3 py-1 group">
              <span className="text-xs text-vault-muted w-28 shrink-0 truncate">{f.field_name}</span>
              <span className="text-xs text-vault-hairline shrink-0 uppercase tracking-wide">{f.field_type}</span>
              <div className="flex-1 min-w-0"><FieldValueDisplay field={f} /></div>
              <div className="opacity-0 group-hover:opacity-100 flex gap-1 transition-opacity shrink-0">
                <button className="text-xs text-vault-accent hover:underline" onClick={() => { setEditingId(f.id); setEditName(f.field_name); setEditValue(f.value_plain ?? ""); setEditType((f.field_type as FieldType) ?? "text"); }}>{t("common.edit")}</button>
                <button className="text-xs text-vault-danger hover:underline" onClick={() => handleDelete(f.id)}>{t("common.delete")}</button>
              </div>
            </div>
          )
        )}

        {adding && (
          <div className="flex gap-2 items-center flex-wrap">
            <input className="input text-xs py-1.5 w-32" placeholder={t("keyDetail.fieldNamePlaceholder")} value={newName} onChange={(e) => setNewName(e.target.value)} autoFocus />
            <select className="input text-xs py-1.5 w-24" value={newType} onChange={(e) => setNewType(e.target.value as FieldType)}>
              {FIELD_TYPES.map((ft) => <option key={ft.value} value={ft.value}>{ft.label}</option>)}
            </select>
            <FieldValueInput type={newType} value={newValue} onChange={setNewValue} placeholder={t("keyDetail.fieldValuePlaceholder")} className="input text-xs py-1.5 flex-1 min-w-0 font-mono" />
            <button className="btn-primary text-xs px-3 py-1.5" onClick={handleAdd} disabled={!newName.trim()}>{t("common.save")}</button>
            <button className="btn-ghost text-xs" onClick={() => { setAdding(false); setNewName(""); setNewValue(""); setNewType("text"); }}>{t("common.cancel")}</button>
          </div>
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// View mode
// ---------------------------------------------------------------------------

function ViewMode({
  apiKey,
  onEdit,
  onDelete,
}: {
  apiKey: ApiKey;
  onEdit: () => void;
  onDelete: () => void;
}) {
  const { t } = useTranslation();
  const [revealedValue, setRevealedValue] = useState<string | null>(null);
  const [copyCountdown, setCopyCountdown] = useState<number | null>(null);
  const [revealError, setRevealError] = useState("");
  const [notes, setNotes] = useState<string | null>(null);
  const [notesLoading, setNotesLoading] = useState(false);
  const [notesRevealed, setNotesRevealed] = useState(false);
  const countdownRef = useRef<ReturnType<typeof setInterval> | null>(null);

  useEffect(() => () => { if (countdownRef.current) clearInterval(countdownRef.current); }, []);

  async function handleRevealNotes() {
    setNotesLoading(true);
    try {
      const res = await keysApi.revealNotes(apiKey.id);
      setNotes(res.notes);
      setNotesRevealed(true);
    } catch {
      setNotes(null);
    } finally {
      setNotesLoading(false);
    }
  }

  async function handleReveal() {
    try {
      const res = await keysApi.reveal(apiKey.id);
      setRevealedValue(res.key_value);
      setRevealError("");
    } catch {
      setRevealError(t("keyDetail.revealError"));
    }
  }

  async function handleCopy() {
    if (!revealedValue) return;
    await navigator.clipboard.writeText(revealedValue);
    setRevealedValue(null);
    setCopyCountdown(CLIPBOARD_CLEAR_SECONDS);
    countdownRef.current = setInterval(() => {
      setCopyCountdown((n) => {
        if (n === null || n <= 1) {
          clearInterval(countdownRef.current!);
          navigator.clipboard.writeText("").catch(() => {});
          return null;
        }
        return n - 1;
      });
    }, 1000);
  }

  return (
    <>
      {/* Header */}
      <div className="flex items-start justify-between mb-6">
        <div>
          <h1 className="text-xl font-semibold text-vault-text">{apiKey.alias}</h1>
          <p className="text-vault-muted">{apiKey.provider}</p>
        </div>
        <div className="flex gap-2">
          <button onClick={onEdit} className="btn-ghost text-sm border border-vault-border">
            {t("common.edit")}
          </button>
          <button onClick={onDelete} className="btn-danger text-sm">
            {t("common.delete")}
          </button>
        </div>
      </div>

      {/* Key value */}
      <div className="card space-y-4 mb-4">
        <div>
          <label className="label">{t("keyForm.keyValue")}</label>
          {revealedValue ? (
            <div className="flex items-center gap-2">
              <code className="flex-1 bg-vault-bg border border-vault-border rounded-lg px-3 py-2 text-sm font-mono text-vault-text break-all">
                {revealedValue}
              </code>
              <button onClick={handleCopy} className="btn-primary text-sm shrink-0">
                {t("keyDetail.copy")}
              </button>
            </div>
          ) : (
            <div className="flex items-center gap-2">
              <div className="flex-1 bg-vault-bg border border-vault-border rounded-lg px-3 py-2 text-sm font-mono text-vault-muted">
                {apiKey.key_prefix
                  ? `${apiKey.key_prefix}••••••••${apiKey.key_suffix ?? ""}`
                  : "••••••••••••••••"}
              </div>
              <button onClick={handleReveal} className="btn-ghost text-sm shrink-0 border border-vault-border">
                {t("keyDetail.reveal")}
              </button>
            </div>
          )}
          {copyCountdown !== null && (
            <p className="text-xs text-vault-muted mt-1.5">
              {t("keyDetail.clipboardClearCountdown", { n: copyCountdown })}
            </p>
          )}
          {revealError && <p className="text-xs text-vault-danger mt-1">{revealError}</p>}
        </div>

        {/* Metadata */}
        <div className="grid grid-cols-2 gap-4 pt-2 border-t border-vault-border">
          <div>
            <label className="label">{t("keyDetail.provider")}</label>
            <p className="text-vault-text text-sm">{apiKey.provider}</p>
          </div>
          <div>
            <label className="label">{t("keyDetail.status")}</label>
            <p className="text-sm">
              {apiKey.is_active
                ? <span className="text-green-600">{t("keyDetail.active")}</span>
                : <span className="text-vault-muted">{t("keyDetail.inactive")}</span>}
            </p>
          </div>
          <div>
            <label className="label">{t("keyDetail.expires")}</label>
            <p className="text-vault-text text-sm">{apiKey.expires_on ?? t("common.never")}</p>
          </div>
          <div>
            <label className="label">{t("keyDetail.lastHealthCheck")}</label>
            <p className="text-vault-text text-sm">
              {apiKey.last_status
                ? <span className={
                    apiKey.last_status === "ok" ? "text-green-600"
                    : apiKey.last_status === "quota" ? "text-yellow-600"
                    : "text-red-600"
                  }>{apiKey.last_status}</span>
                : <span className="text-vault-muted">{t("keyDetail.notChecked")}</span>}
            </p>
          </div>
          <div>
            <label className="label">{t("keyDetail.added")}</label>
            <p className="text-vault-text text-sm">
              {new Date(apiKey.created_at).toLocaleDateString()}
            </p>
          </div>
          <div>
            <label className="label">{t("keyDetail.updated")}</label>
            <p className="text-vault-text text-sm">
              {new Date(apiKey.updated_at).toLocaleDateString()}
            </p>
          </div>
        </div>

        {apiKey.tags.length > 0 && (
          <div className="pt-2 border-t border-vault-border">
            <label className="label">{t("keyDetail.tags")}</label>
            <div className="flex flex-wrap gap-1.5 mt-1">
              {apiKey.tags.map((tag) => (
                <span key={tag} className="badge-indigo">{tag}</span>
              ))}
            </div>
          </div>
        )}

        {/* Notes */}
        <div className="pt-2 border-t border-vault-border">
          <div className="flex items-center justify-between mb-1">
            <label className="label mb-0">{t("keyForm.notes")}</label>
            {!notesRevealed && (
              <button
                className="text-xs text-vault-accent hover:underline"
                onClick={handleRevealNotes}
                disabled={notesLoading}
              >
                {notesLoading ? t("common.loading") : t("keyDetail.reveal")}
              </button>
            )}
          </div>
          {notesRevealed
            ? notes
              ? <p className="text-sm text-vault-text whitespace-pre-wrap">{notes}</p>
              : <p className="text-sm text-vault-muted">{t("keyDetail.noNotes")}</p>
            : <p className="text-sm text-vault-muted italic">{t("keyDetail.notesHidden")}</p>
          }
        </div>

        <CustomFieldsSection keyId={apiKey.id} />
      </div>
    </>
  );
}

// ---------------------------------------------------------------------------
// Edit mode
// ---------------------------------------------------------------------------

function EditMode({
  apiKey,
  categories,
  onSaved,
  onCancel,
}: {
  apiKey: ApiKey;
  categories: Category[];
  onSaved: (updated: ApiKey) => void;
  onCancel: () => void;
}) {
  const { t } = useTranslation();
  const [alias, setAlias] = useState(apiKey.alias);
  const [provider, setProvider] = useState(apiKey.provider);
  const [keyValue, setKeyValue] = useState("");          // blank = keep existing
  const [notes, setNotes] = useState("");
  const [notesLoaded, setNotesLoaded] = useState(false);
  const [expiresOn, setExpiresOn] = useState(apiKey.expires_on ?? "");
  const [categoryId, setCategoryId] = useState<number | null>(apiKey.category_id);
  const [isActive, setIsActive] = useState(apiKey.is_active);
  const [tagsInput, setTagsInput] = useState(apiKey.tags.join(", "));
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  // Pre-load existing notes so they aren't wiped on save
  useEffect(() => {
    keysApi.revealNotes(apiKey.id)
      .then((res) => { setNotes(res.notes ?? ""); setNotesLoaded(true); })
      .catch(() => { setNotesLoaded(true); });
  }, [apiKey.id]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    if (!alias.trim()) { setError(t("keyForm.errors.aliasRequired")); return; }
    if (!provider.trim()) { setError(t("keyForm.errors.providerRequired")); return; }

    setLoading(true);
    try {
      const tags = tagsInput
        .split(/[,\s]+/)
        .map((t) => t.trim())
        .filter(Boolean);

      const updated = await keysApi.update(apiKey.id, {
        alias: alias.trim(),
        provider: provider.trim(),
        ...(keyValue ? { key_value: keyValue } : {}),
        ...(notesLoaded ? { notes: notes || null } : {}),
        expires_on: expiresOn || null,
        category_id: categoryId,
        is_active: isActive,
        tags,
      });
      onSaved(updated);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t("keyForm.errors.failed"));
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
      <div className="flex items-center justify-between mb-6">
        <h1 className="text-xl font-semibold text-vault-text">{t("keyForm.editTitle")}</h1>
      </div>

      <form onSubmit={handleSubmit} className="space-y-5">
        <div className="card space-y-4">
          <h2 className="text-sm font-medium text-vault-text">{t("keyForm.basicInfo")}</h2>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="label">{t("keyForm.alias")} *</label>
              <input
                className="input"
                value={alias}
                onChange={(e) => setAlias(e.target.value)}
                required
                autoFocus
              />
            </div>
            <div>
              <label className="label">{t("keyForm.provider")} *</label>
              <input
                className="input"
                value={provider}
                onChange={(e) => setProvider(e.target.value)}
                required
              />
            </div>
          </div>

          <div>
            <label className="label">{t("keyForm.newKeyValue")}</label>
            <input
              className="input font-mono"
              type="password"
              placeholder={t("keyForm.newKeyValuePlaceholder")}
              value={keyValue}
              onChange={(e) => setKeyValue(e.target.value)}
            />
          </div>

          <div>
            <label className="label">{t("keyForm.notes")}</label>
            <textarea
              className="input resize-none"
              rows={3}
              placeholder={notesLoaded ? t("keyForm.notesPlaceholder") : t("common.loading")}
              value={notes}
              disabled={!notesLoaded}
              onChange={(e) => setNotes(e.target.value)}
            />
          </div>
        </div>

        <div className="card space-y-4">
          <h2 className="text-sm font-medium text-vault-text">{t("keyForm.metadata")}</h2>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="label">{t("keyForm.expiryDate")}</label>
              <input
                className="input"
                type="date"
                value={expiresOn}
                onChange={(e) => setExpiresOn(e.target.value)}
              />
            </div>
            <div>
              <label className="label">{t("keyForm.category")}</label>
              <select
                className="input"
                value={categoryId ?? ""}
                onChange={(e) => setCategoryId(e.target.value ? Number(e.target.value) : null)}
              >
                <option value="">{t("keyForm.noneCategory")}</option>
                {categories.map((c) => (
                  <option key={c.id} value={c.id}>{c.name}</option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label className="label">{t("keyForm.tags")}</label>
            <input
              className="input"
              placeholder={t("keyForm.tagsPlaceholder")}
              value={tagsInput}
              onChange={(e) => setTagsInput(e.target.value)}
            />
          </div>

          <div className="flex items-center gap-3">
            <input
              id="is_active"
              type="checkbox"
              className="accent-vault-accent w-4 h-4"
              checked={isActive}
              onChange={(e) => setIsActive(e.target.checked)}
            />
            <label htmlFor="is_active" className="text-sm text-vault-text cursor-pointer">
              {t("keyForm.isActiveLabel")}
            </label>
          </div>
        </div>

        {error && (
          <div className="alert-error text-sm">
            {error}
          </div>
        )}

        <div className="flex gap-3">
          <button type="submit" className="btn-primary" disabled={loading}>
            {loading ? t("common.saving") : t("keyForm.saveChanges")}
          </button>
          <button type="button" className="btn-ghost" onClick={onCancel}>
            {t("common.cancel")}
          </button>
        </div>
      </form>

      {/* Custom fields — editable independently from key metadata */}
      <div className="card mt-4">
        <CustomFieldsSection keyId={apiKey.id} />
      </div>
    </>
  );
}

// ---------------------------------------------------------------------------
// Page shell
// ---------------------------------------------------------------------------

export function KeyDetailPage() {
  const { t } = useTranslation();
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();

  const [apiKey, setApiKey] = useState<ApiKey | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [loading, setLoading] = useState(true);

  const isEditing = searchParams.get("edit") === "1";

  useEffect(() => {
    if (!id) return;
    Promise.all([keysApi.get(Number(id)), catsApi.list()])
      .then(([k, c]) => { setApiKey(k); setCategories(c); })
      .catch(() => navigate("/dashboard/keys", { replace: true }))
      .finally(() => setLoading(false));
  }, [id]);

  async function handleDelete() {
    if (!id || !confirm(t("keyDetail.deleteConfirm"))) return;
    await keysApi.delete(Number(id));
    navigate("/dashboard/keys", { replace: true });
  }

  if (loading) {
    return <div className="p-8 text-vault-muted animate-pulse">{t("common.loading")}</div>;
  }
  if (!apiKey) return null;

  return (
    <div className="p-8 max-w-2xl">
      <div className="flex items-center gap-4 mb-6">
        <button
          onClick={() => navigate("/dashboard/keys")}
          className="text-vault-muted hover:text-vault-text transition-colors text-sm"
        >
          {t("keyDetail.backLink")}
        </button>
      </div>

      {isEditing ? (
        <EditMode
          apiKey={apiKey}
          categories={categories}
          onSaved={(updated) => {
            setApiKey(updated);
            setSearchParams({});      // clear ?edit=1 → back to view mode
          }}
          onCancel={() => setSearchParams({})}
        />
      ) : (
        <ViewMode
          apiKey={apiKey}
          onEdit={() => setSearchParams({ edit: "1" })}
          onDelete={handleDelete}
        />
      )}
    </div>
  );
}
