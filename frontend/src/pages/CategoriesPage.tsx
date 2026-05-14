import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { categories as catsApi, type Category, ApiError } from "../lib/api";

const PRESET_COLORS = [
  "#6366f1", "#3b82f6", "#0ea5e9", "#10b981", "#84cc16",
  "#f59e0b", "#f97316", "#ef4444", "#ec4899", "#8b5cf6",
];

function ColorPicker({ value, onChange }: { value: string; onChange: (c: string) => void }) {
  return (
    <div className="flex flex-wrap gap-2 mt-1">
      {PRESET_COLORS.map((c) => (
        <button
          key={c}
          type="button"
          onClick={() => onChange(c)}
          className="w-6 h-6 rounded-full transition-transform hover:scale-110"
          style={{
            backgroundColor: c,
            outline: value === c ? `2px solid ${c}` : "none",
            outlineOffset: 2,
          }}
        />
      ))}
      <input
        type="color"
        value={value || "#6366f1"}
        onChange={(e) => onChange(e.target.value)}
        className="w-6 h-6 rounded cursor-pointer border-0 p-0"
        title="Custom color"
      />
    </div>
  );
}

function CategoryRow({
  cat,
  onSaved,
  onDelete,
}: {
  cat: Category;
  onSaved: (updated: Category) => void;
  onDelete: () => void;
}) {
  const { t } = useTranslation();
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(cat.name);
  const [description, setDescription] = useState(cat.description ?? "");
  const [color, setColor] = useState(cat.color_hex ?? "#6366f1");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function handleSave() {
    if (!name.trim()) return;
    setLoading(true);
    setError("");
    try {
      const updated = await catsApi.update(cat.id, {
        name: name.trim(),
        description: description.trim() || undefined,
        color_hex: color,
      });
      onSaved(updated);
      setEditing(false);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t("common.error"));
    } finally {
      setLoading(false);
    }
  }

  if (editing) {
    return (
      <div className="card space-y-3">
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="label">{t("categories.form.name")}</label>
            <input
              className="input"
              value={name}
              onChange={(e) => setName(e.target.value)}
              autoFocus
            />
          </div>
          <div>
            <label className="label">{t("categories.form.description")}</label>
            <input
              className="input"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          </div>
        </div>
        <div>
          <label className="label">{t("categories.form.color")}</label>
          <ColorPicker value={color} onChange={setColor} />
        </div>
        {error && <div className="alert-error text-sm">{error}</div>}
        <div className="flex gap-2">
          <button className="btn-primary" onClick={handleSave} disabled={loading || !name.trim()}>
            {loading ? t("common.saving") : t("common.save")}
          </button>
          <button className="btn-ghost" onClick={() => { setEditing(false); setName(cat.name); setDescription(cat.description ?? ""); setColor(cat.color_hex ?? "#6366f1"); }}>
            {t("common.cancel")}
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="card flex items-center gap-4">
      <div
        className="w-4 h-4 rounded-full shrink-0"
        style={{ backgroundColor: cat.color_hex ?? "#93939f" }}
      />
      <div className="flex-1 min-w-0">
        <p className="text-sm font-medium text-vault-text">{cat.name}</p>
        {cat.description && (
          <p className="text-xs text-vault-muted truncate">{cat.description}</p>
        )}
      </div>
      <div className="flex gap-2 shrink-0">
        <button
          className="btn-ghost text-xs border border-vault-border"
          onClick={() => setEditing(true)}
        >
          {t("common.edit")}
        </button>
        <button className="btn-danger text-xs" onClick={onDelete}>
          {t("common.delete")}
        </button>
      </div>
    </div>
  );
}

export function CategoriesPage() {
  const { t } = useTranslation();
  const [cats, setCats] = useState<Category[]>([]);
  const [loading, setLoading] = useState(true);

  // New category form
  const [newName, setNewName] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [newColor, setNewColor] = useState("#6366f1");
  const [addLoading, setAddLoading] = useState(false);
  const [addError, setAddError] = useState("");

  useEffect(() => {
    catsApi.list().then(setCats).finally(() => setLoading(false));
  }, []);

  async function handleAdd(e: React.FormEvent) {
    e.preventDefault();
    if (!newName.trim()) return;
    setAddLoading(true);
    setAddError("");
    try {
      const created = await catsApi.create({
        name: newName.trim(),
        description: newDesc.trim() || undefined,
        color_hex: newColor,
      });
      setCats((prev) => [...prev, created]);
      setNewName("");
      setNewDesc("");
      setNewColor("#6366f1");
    } catch (err) {
      setAddError(err instanceof ApiError ? err.detail : t("common.error"));
    } finally {
      setAddLoading(false);
    }
  }

  async function handleDelete(id: number) {
    if (!confirm(t("categories.deleteConfirm"))) return;
    await catsApi.delete(id);
    setCats((prev) => prev.filter((c) => c.id !== id));
  }

  if (loading) {
    return <div className="p-8 text-vault-muted animate-pulse">{t("common.loading")}</div>;
  }

  return (
    <div className="p-8 max-w-2xl">
      <div className="mb-6">
        <h1 className="text-xl font-semibold text-vault-text">{t("categories.title")}</h1>
        <p className="text-vault-muted text-sm mt-1">{t("categories.subtitle")}</p>
      </div>

      {/* Add new */}
      <div className="card mb-6">
        <h2 className="text-sm font-medium text-vault-text mb-3">{t("categories.addNew")}</h2>
        <form onSubmit={handleAdd} className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="label">{t("categories.form.name")} *</label>
              <input
                className="input"
                placeholder={t("categories.form.namePlaceholder")}
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                required
              />
            </div>
            <div>
              <label className="label">{t("categories.form.description")}</label>
              <input
                className="input"
                placeholder={t("categories.form.descPlaceholder")}
                value={newDesc}
                onChange={(e) => setNewDesc(e.target.value)}
              />
            </div>
          </div>
          <div>
            <label className="label">{t("categories.form.color")}</label>
            <ColorPicker value={newColor} onChange={setNewColor} />
          </div>
          {addError && <div className="alert-error text-sm">{addError}</div>}
          <button type="submit" className="btn-primary" disabled={addLoading || !newName.trim()}>
            {addLoading ? t("common.saving") : t("categories.addButton")}
          </button>
        </form>
      </div>

      {/* List */}
      {cats.length === 0 ? (
        <div className="card text-center py-10">
          <p className="text-vault-muted text-sm">{t("categories.empty")}</p>
        </div>
      ) : (
        <div className="space-y-2">
          {cats.map((cat) => (
            <CategoryRow
              key={cat.id}
              cat={cat}
              onSaved={(updated) =>
                setCats((prev) => prev.map((c) => (c.id === updated.id ? updated : c)))
              }
              onDelete={() => handleDelete(cat.id)}
            />
          ))}
        </div>
      )}
    </div>
  );
}
