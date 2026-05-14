import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { vault, tauriKeychain, ApiError } from "../lib/api";

interface Props {
  onUnlocked: () => void;
}

export function UnlockPage({ onUnlocked }: Props) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const [bioAvailable, setBioAvailable] = useState(false);
  const [bioEnrolled, setBioEnrolled] = useState(false);
  const [bioLoading, setBioLoading] = useState(false);

  useEffect(() => {
    async function checkBiometric() {
      try {
        const [avail, status] = await Promise.all([
          tauriKeychain.biometricAvailable(),
          vault.biometricStatus(),
        ]);
        setBioAvailable(avail);
        setBioEnrolled(status.enrolled);
        if (avail && status.enrolled) handleTouchId();
      } catch {
        // optional
      }
    }
    checkBiometric();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleTouchId() {
    setError("");
    setBioLoading(true);
    try {
      await tauriKeychain.authenticate("Unlock your AccountManagement vault");
      const nonce = await tauriKeychain.loadSecret();
      if (!nonce) { setError(t("unlock.errors.touchIdNoSecret")); return; }
      await vault.unlockBiometric(nonce);
      onUnlocked();
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.status === 401 ? t("unlock.errors.touchIdFailed") : `Unlock error: ${err.detail}`);
      } else if (err instanceof Error) {
        const msg = err.message.toLowerCase();
        if (!msg.includes("cancel") && !msg.includes("user")) setError(err.message);
      }
    } finally {
      setBioLoading(false);
    }
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      await vault.unlock(password);
      onUnlocked();
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setError(t("unlock.errors.wrongPassword"));
      } else {
        setError(t("unlock.errors.backendDown"));
      }
    } finally {
      setLoading(false);
    }
  }

  const showTouchId = bioAvailable && bioEnrolled;

  return (
    <div className="flex items-center justify-center min-h-screen bg-vault-bg">
      <div className="w-full max-w-sm px-6">

        {/* Logo mark */}
        <div className="text-center mb-10">
          <div className="inline-flex items-center justify-center w-14 h-14 rounded-cohere-card bg-vault-primary mb-5">
            <svg className="w-7 h-7 text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5}
                d="M16.5 10.5V6.75a4.5 4.5 0 10-9 0v3.75m-.75 11.25h10.5a2.25 2.25 0 002.25-2.25v-6.75a2.25 2.25 0 00-2.25-2.25H6.75a2.25 2.25 0 00-2.25 2.25v6.75a2.25 2.25 0 002.25 2.25z" />
            </svg>
          </div>
          <h1 className="text-2xl font-semibold text-vault-text tracking-tight">{t("unlock.title")}</h1>
          <p className="text-vault-muted text-sm mt-1.5">
            {showTouchId ? t("unlock.subtitleWithTouchId") : t("unlock.subtitle")}
          </p>
        </div>

        {/* Touch ID */}
        {showTouchId && (
          <button
            type="button"
            className="w-full mb-4 flex items-center justify-center gap-3 py-3 px-4
                       rounded-cohere-card border border-vault-border bg-vault-surface
                       hover:bg-vault-stone text-vault-text transition-colors disabled:opacity-50"
            onClick={handleTouchId}
            disabled={bioLoading}
          >
            <svg className="w-5 h-5 text-vault-accent" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5}
                d="M7.864 4.243A7.5 7.5 0 0119.5 10.5c0 2.92-.556 5.709-1.568 8.268M5.742 6.364A7.465 7.465 0 004.5 10.5a7.464 7.464 0 01-1.15 3.993m1.989 3.559A11.209 11.209 0 008.25 10.5a3.75 3.75 0 117.5 0c0 .527-.021 1.049-.064 1.565M12 10.5a14.94 14.94 0 01-3.6 9.75m6.633-4.596a18.666 18.666 0 01-2.485 5.33" />
            </svg>
            <span className="text-sm font-medium">
              {bioLoading ? t("unlock.waitingTouchId") : t("unlock.touchId")}
            </span>
          </button>
        )}

        {showTouchId && (
          <div className="flex items-center gap-3 mb-4">
            <div className="flex-1 h-px bg-vault-hairline" />
            <span className="text-xs text-vault-muted">{t("unlock.orUsePassword")}</span>
            <div className="flex-1 h-px bg-vault-hairline" />
          </div>
        )}

        {/* Password card */}
        <div className="card">
          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="label">{t("unlock.masterPassword")}</label>
              <input
                className="input"
                type="password"
                placeholder={t("unlock.placeholder")}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoFocus={!showTouchId}
                required
              />
            </div>
            {error && (
              <div className="alert-error text-sm">{error}</div>
            )}
            <button type="submit" className="btn-primary w-full" disabled={loading || !password}>
              {loading ? t("unlock.unlocking") : t("unlock.unlockButton")}
            </button>
          </form>
        </div>

        <p className="text-center text-xs text-vault-muted mt-5">
          {t("unlock.forgotPassword")}{" "}
          <span
            className="text-vault-accent cursor-pointer hover:underline"
            onClick={() => navigate("/recovery")}
          >
            {t("unlock.recoverWithPhrase")}
          </span>
        </p>
      </div>
    </div>
  );
}
