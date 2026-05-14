import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { keys as keysApi, categories as catsApi, type Category, ApiError } from "../lib/api";

interface CustomField {
  field_name: string;
  is_secret: boolean;
  value: string;
}

export function AddKeyPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [categories, setCategories] = useState<Category[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  // Form state
  const [alias, setAlias] = useState("");
  const [provider, setProvider] = useState("");
  const [keyValue, setKeyValue] = useState("");
  const [notes, setNotes] = useState("");
  const [expiresOn, setExpiresOn] = useState("");
  const [categoryId, setCategoryId] = useState<number | null>(null);
  const [tagsInput, setTagsInput] = useState("");
  const [customFields, setCustomFields] = useState<CustomField[]>([]);

  useEffect(() => {
    catsApi.list().then(setCategories);
  }, []);

  function addCustomField() {
    setCustomFields((cf) => [...cf, { field_name: "", is_secret: false, value: "" }]);
  }

  function removeCustomField(i: number) {
    setCustomFields((cf) => cf.filter((_, idx) => idx !== i));
  }

  function updateCustomField(i: number, patch: Partial<CustomField>) {
    setCustomFields((cf) => cf.map((f, idx) => (idx === i ? { ...f, ...patch } : f)));
  }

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

      const key = await keysApi.create({
        alias: alias.trim(),
        provider: provider.trim(),
        key_value: keyValue || undefined,
        notes: notes || undefined,
        expires_on: expiresOn || undefined,
        category_id: categoryId ?? undefined,
        tags,
        custom_fields: customFields.filter((cf) => cf.field_name.trim()),
      });

      navigate(`/dashboard/keys/${key.id}`, { replace: true });
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.detail);
      } else {
        setError(t("keyForm.errors.failed"));
      }
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="p-8 max-w-2xl">
      <div className="flex items-center gap-4 mb-6">
        <button
          onClick={() => navigate(-1)}
          className="text-vault-muted hover:text-vault-text transition-colors"
        >
          ← {t("common.back")}
        </button>
      </div>

      <h1 className="text-xl font-semibold text-vault-text mb-6">{t("keyForm.addTitle")}</h1>

      <form onSubmit={handleSubmit} className="space-y-6">
        {/* Basic info */}
        <div className="card space-y-4">
          <h2 className="text-sm font-medium text-vault-text">{t("keyForm.basicInfo")}</h2>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="label">
                {t("keyForm.alias")} <span className="text-vault-danger">*</span>
              </label>
              <input
                className="input"
                placeholder={t("keyForm.aliasPlaceholder")}
                value={alias}
                onChange={(e) => setAlias(e.target.value)}
                required
                autoFocus
              />
            </div>
            <div>
              <label className="label">
                {t("keyForm.provider")} <span className="text-vault-danger">*</span>
              </label>
              <input
                className="input"
                placeholder={t("keyForm.providerPlaceholder")}
                value={provider}
                onChange={(e) => setProvider(e.target.value)}
                required
              />
            </div>
          </div>

          <div>
            <label className="label">{t("keyForm.keyValue")}</label>
            <input
              className="input font-mono"
              type="password"
              placeholder={t("keyForm.keyValuePlaceholder")}
              value={keyValue}
              onChange={(e) => setKeyValue(e.target.value)}
            />
            <p className="text-xs text-vault-muted mt-1">{t("keyForm.keyValueHint")}</p>
          </div>

          <div>
            <label className="label">{t("keyForm.notes")}</label>
            <textarea
              className="input resize-none"
              rows={2}
              placeholder={t("keyForm.notesPlaceholder")}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
            />
          </div>
        </div>

        {/* Metadata */}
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
        </div>

        {/* Custom fields */}
        <div className="card space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-medium text-vault-text">{t("keyForm.customFields")}</h2>
            <button type="button" onClick={addCustomField} className="btn-ghost text-xs border border-vault-border">
              {t("keyForm.addField")}
            </button>
          </div>

          {customFields.length === 0 && (
            <p className="text-vault-muted text-sm">{t("keyForm.noCustomFields")}</p>
          )}

          {customFields.map((cf, i) => (
            <div key={i} className="grid grid-cols-[1fr_1fr_auto_auto] gap-2 items-center">
              <input
                className="input text-sm"
                placeholder={t("keyForm.fieldName")}
                value={cf.field_name}
                onChange={(e) => updateCustomField(i, { field_name: e.target.value })}
              />
              <input
                className="input text-sm"
                type={cf.is_secret ? "password" : "text"}
                placeholder={t("keyForm.fieldValue")}
                value={cf.value}
                onChange={(e) => updateCustomField(i, { value: e.target.value })}
              />
              <label className="flex items-center gap-1.5 text-xs text-vault-muted cursor-pointer whitespace-nowrap">
                <input
                  type="checkbox"
                  checked={cf.is_secret}
                  onChange={(e) => updateCustomField(i, { is_secret: e.target.checked })}
                  className="accent-vault-accent"
                />
                {t("keyForm.secret")}
              </label>
              <button
                type="button"
                onClick={() => removeCustomField(i)}
                className="text-vault-muted hover:text-vault-danger transition-colors p-1"
              >
                ✕
              </button>
            </div>
          ))}
        </div>

        {error && (
          <div className="alert-error text-sm">
            {error}
          </div>
        )}

        {/* Actions */}
        <div className="flex gap-3">
          <button type="submit" className="btn-primary" disabled={loading}>
            {loading ? t("common.saving") : t("keyForm.saveKey")}
          </button>
          <button type="button" className="btn-ghost" onClick={() => navigate(-1)}>
            {t("common.cancel")}
          </button>
        </div>
      </form>
    </div>
  );
}
