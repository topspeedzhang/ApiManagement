import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { vault, ApiError } from "../lib/api";

interface Props {
  onRecovered: () => void;
}

export function RecoveryPage({ onRecovered }: Props) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [phrase, setPhrase] = useState("");
  const [newPwd, setNewPwd] = useState("");
  const [confirmPwd, setConfirmPwd] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [step, setStep] = useState<"phrase" | "password">("phrase");
  const [, setPhraseValid] = useState<boolean | null>(null);
  const [verifying, setVerifying] = useState(false);

  async function handleVerifyPhrase() {
    const trimmed = phrase.trim();
    if (trimmed.split(/\s+/).length !== 24) {
      setError(t("recovery.errors.notEnoughWords"));
      return;
    }
    setVerifying(true);
    setError("");
    try {
      const res = await vault.verifyRecovery(trimmed);
      if (res.valid) {
        setPhraseValid(true);
        setStep("password");
      } else {
        setPhraseValid(false);
        setError(
          res.reason === "wrong_phrase"
            ? t("recovery.errors.wrongPhrase")
            : t("recovery.errors.invalidPhrase")
        );
      }
    } catch {
      setError(t("recovery.errors.connectionError"));
    } finally {
      setVerifying(false);
    }
  }

  async function handleRecover(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    if (newPwd !== confirmPwd) { setError(t("recovery.errors.mismatch")); return; }
    if (newPwd.length < 8) { setError(t("recovery.errors.tooShort")); return; }

    setLoading(true);
    try {
      await vault.unlockRecovery(phrase.trim(), newPwd);
      onRecovered();
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.detail);
      } else {
        setError(t("recovery.errors.failed"));
      }
    } finally {
      setLoading(false);
    }
  }

  const wordCount = phrase.trim() ? phrase.trim().split(/\s+/).length : 0;

  return (
    <div className="flex items-center justify-center min-h-screen bg-vault-bg">
      <div className="w-full max-w-lg px-6">
        <div className="text-center mb-8">
          <div className="inline-flex items-center justify-center w-14 h-14 rounded-cohere-card bg-vault-primary mb-4">
            <svg className="w-7 h-7 text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5}
                d="M9 12.75L11.25 15 15 9.75m-3-7.036A11.959 11.959 0 013.598 6 11.99 11.99 0 003 9.749c0 5.592 3.824 10.29 9 11.623 5.176-1.332 9-6.03 9-11.622 0-1.31-.21-2.571-.598-3.751h-.152c-3.196 0-6.1-1.248-8.25-3.285z" />
            </svg>
          </div>
          <h1 className="text-2xl font-semibold text-vault-text">{t("recovery.title")}</h1>
          <p className="text-vault-muted text-sm mt-1">
            {step === "phrase"
              ? t("recovery.step1Subtitle")
              : t("recovery.step2Subtitle")}
          </p>
        </div>

        {/* Step 1: Enter phrase */}
        {step === "phrase" && (
          <div className="card space-y-4">
            <div>
              <label className="label">
                {t("recovery.phraseLabel")}
                <span className="ml-2 text-xs text-vault-muted">
                  {t("recovery.wordCount", { count: wordCount })}
                </span>
              </label>
              <textarea
                className="input resize-none font-mono text-sm"
                rows={5}
                placeholder={t("recovery.phrasePlaceholder")}
                value={phrase}
                onChange={(e) => {
                  setPhrase(e.target.value);
                  setPhraseValid(null);
                  setError("");
                }}
                spellCheck={false}
              />
            </div>

            {error && (
              <div className="alert-error text-sm">
                {error}
              </div>
            )}

            <button
              className="btn-primary w-full"
              onClick={handleVerifyPhrase}
              disabled={verifying || wordCount < 24}
            >
              {verifying ? t("recovery.verifying") : t("recovery.verifyPhrase")}
            </button>

            <button
              className="btn-ghost w-full text-sm"
              onClick={() => navigate("/unlock")}
            >
              {t("recovery.backToUnlock")}
            </button>
          </div>
        )}

        {/* Step 2: Set new password */}
        {step === "password" && (
          <div className="card space-y-4">
            <div className="alert-success text-sm">
              {t("recovery.phraseVerified")}
            </div>

            <form onSubmit={handleRecover} className="space-y-3">
              <div>
                <label className="label">{t("recovery.newPassword")}</label>
                <input
                  className="input"
                  type="password"
                  placeholder={t("recovery.newPasswordPlaceholder")}
                  value={newPwd}
                  onChange={(e) => setNewPwd(e.target.value)}
                  autoFocus
                  required
                />
              </div>
              <div>
                <label className="label">{t("recovery.confirmPassword")}</label>
                <input
                  className="input"
                  type="password"
                  placeholder={t("recovery.confirmPlaceholder")}
                  value={confirmPwd}
                  onChange={(e) => setConfirmPwd(e.target.value)}
                  required
                />
              </div>

              {error && (
                <div className="alert-error text-sm">
                  {error}
                </div>
              )}

              <button type="submit" className="btn-primary w-full" disabled={loading}>
                {loading ? t("recovery.submitting") : t("recovery.submit")}
              </button>
            </form>
          </div>
        )}
      </div>
    </div>
  );
}
