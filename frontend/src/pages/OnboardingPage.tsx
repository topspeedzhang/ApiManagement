import React, { useState } from "react";
import { useTranslation } from "react-i18next";
import { vault, ApiError } from "../lib/api";

type Step = "welcome" | "password" | "recovery";

interface Props {
  onComplete: () => void;
}

// ─── Password strength ────────────────────────────────────────────────────────

function getStrength(pw: string): { score: number; label: string; color: string } {
  if (pw.length === 0) return { score: 0, label: "", color: "" };
  let score = 0;
  if (pw.length >= 8) score++;
  if (pw.length >= 12) score++;
  if (/[A-Z]/.test(pw)) score++;
  if (/[0-9]/.test(pw)) score++;
  if (/[^A-Za-z0-9]/.test(pw)) score++;

  if (score <= 1) return { score, label: "Weak", color: "bg-red-500" };
  if (score <= 2) return { score, label: "Fair", color: "bg-yellow-500" };
  if (score <= 3) return { score, label: "Good", color: "bg-blue-400" };
  return { score, label: "Strong", color: "bg-green-500" };
}

// ─── Step indicator ───────────────────────────────────────────────────────────

const STEPS: Step[] = ["welcome", "password", "recovery"];

function StepDots({ current }: { current: Step }) {
  const { t } = useTranslation();
  const idx = STEPS.indexOf(current);
  const labels = [t("onboarding.steps.welcome"), t("onboarding.steps.setPassword"), t("onboarding.steps.recoveryPhrase")];
  return (
    <div className="flex items-center justify-center gap-2 mb-8">
      {STEPS.map((s, i) => (
        <React.Fragment key={s}>
          <div className="flex flex-col items-center gap-1">
            <div
              className={`w-8 h-8 rounded-full flex items-center justify-center text-xs font-semibold transition-all duration-200 ${
                i < idx
                  ? "bg-vault-text text-white"
                  : i === idx
                  ? "bg-vault-primary text-white ring-4 ring-vault-primary/20"
                  : "bg-vault-border text-vault-muted"
              }`}
            >
              {i < idx ? "✓" : i + 1}
            </div>
            <span className={`text-[10px] whitespace-nowrap ${i === idx ? "text-vault-text" : "text-vault-muted"}`}>
              {labels[i]}
            </span>
          </div>
          {i < STEPS.length - 1 && (
            <div className={`w-10 h-px mb-4 transition-colors duration-200 ${i < idx ? "bg-vault-text" : "bg-vault-hairline"}`} />
          )}
        </React.Fragment>
      ))}
    </div>
  );
}

// ─── Feature card ─────────────────────────────────────────────────────────────

function FeatureCard({
  icon,
  title,
  desc,
}: {
  icon: React.ReactNode;
  title: string;
  desc: string;
}) {
  return (
    <div className="flex items-start gap-3 p-4 rounded-cohere-card bg-vault-surface border border-vault-border">
      <div className="mt-0.5 flex-shrink-0 w-8 h-8 rounded-lg bg-vault-stone flex items-center justify-center text-vault-text">
        {icon}
      </div>
      <div>
        <p className="text-sm font-medium text-vault-text">{title}</p>
        <p className="text-xs text-vault-muted mt-0.5 leading-relaxed">{desc}</p>
      </div>
    </div>
  );
}

// ─── Main component ───────────────────────────────────────────────────────────

export function OnboardingPage({ onComplete }: Props) {
  const { t } = useTranslation();
  const [step, setStep] = useState<Step>("welcome");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [recoveryPhrase, setRecoveryPhrase] = useState("");
  const [phraseConfirmed, setPhraseConfirmed] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const strength = getStrength(password);

  async function handleCreateVault(e: React.FormEvent) {
    e.preventDefault();
    setError("");

    if (password.length < 8) {
      setError("Password must be at least 8 characters.");
      return;
    }
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }

    setLoading(true);
    try {
      const res = await vault.create(password);
      setRecoveryPhrase(res.recovery_phrase);
      setStep("recovery");
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.detail);
      } else {
        setError(t("onboarding.password.errors.failed"));
      }
    } finally {
      setLoading(false);
    }
  }

  function handleProceedFromRecovery() {
    if (!phraseConfirmed) {
      setError(t("onboarding.recovery.errors.notConfirmed"));
      return;
    }
    onComplete();
  }

  return (
    <div className="flex items-center justify-center min-h-screen bg-vault-bg">
      <div className="w-full max-w-lg px-6 py-10">

        {/* Step indicator — hidden on welcome */}
        {step !== "welcome" && <StepDots current={step} />}

        {/* ── STEP 1: Welcome ────────────────────────────────────────────── */}
        {step === "welcome" && (
          <div className="animate-fadeIn">
            {/* Logo */}
            <div className="text-center mb-8">
              <div className="inline-flex items-center justify-center w-16 h-16 rounded-cohere-card bg-vault-primary mb-5">
                <svg className="w-8 h-8 text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5}
                    d="M15 7a2 2 0 012 2m4 0a6 6 0 01-7.743 5.743L11 17H9v2H7v2H4a1 1 0 01-1-1v-2.586a1 1 0 01.293-.707l5.964-5.964A6 6 0 1121 9z" />
                </svg>
              </div>
              <h1 className="text-3xl font-bold text-vault-text tracking-tight">{t("onboarding.welcome.title")}</h1>
              <p className="text-vault-muted text-sm mt-2 max-w-sm mx-auto leading-relaxed">
                {t("onboarding.welcome.subtitle")}
              </p>
            </div>

            {/* Feature grid */}
            <div className="space-y-3 mb-8">
              <FeatureCard
                icon={<svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z" /></svg>}
                title={t("onboarding.welcome.features.encryption.title")}
                desc={t("onboarding.welcome.features.encryption.desc")}
              />
              <FeatureCard
                icon={<svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 3H5a2 2 0 00-2 2v4m6-6h10a2 2 0 012 2v4M9 3v18m0 0h10a2 2 0 002-2V9M9 21H5a2 2 0 01-2-2V9m0 0h18" /></svg>}
                title={t("onboarding.welcome.features.organize.title")}
                desc={t("onboarding.welcome.features.organize.desc")}
              />
              <FeatureCard
                icon={<svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12.75L11.25 15 15 9.75M21 12c0 1.268-.63 2.39-1.593 3.068a3.745 3.745 0 01-1.043 3.296 3.745 3.745 0 01-3.296 1.043A3.745 3.745 0 0112 21c-1.268 0-2.39-.63-3.068-1.593a3.746 3.746 0 01-3.296-1.043 3.745 3.745 0 01-1.043-3.296A3.745 3.745 0 013 12c0-1.268.63-2.39 1.593-3.068a3.745 3.745 0 011.043-3.296 3.746 3.746 0 013.296-1.043A3.746 3.746 0 0112 3c1.268 0 2.39.63 3.068 1.593a3.746 3.746 0 013.296 1.043 3.746 3.746 0 011.043 3.296A3.745 3.745 0 0121 12z" /></svg>}
                title={t("onboarding.welcome.features.health.title")}
                desc={t("onboarding.welcome.features.health.desc")}
              />
              <FeatureCard
                icon={<svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8.25 3v1.5M4.5 8.25H3m18 0h-1.5M4.5 12H3m18 0h-1.5m-15 3.75H3m18 0h-1.5M8.25 19.5V21M12 3v1.5m0 15V21m3.75-18v1.5m0 15V21m-9-1.5h10.5a2.25 2.25 0 002.25-2.25V6.75a2.25 2.25 0 00-2.25-2.25H6.75A2.25 2.25 0 004.5 6.75v10.5a2.25 2.25 0 002.25 2.25zm.75-12h9v9h-9v-9z" /></svg>}
                title={t("onboarding.welcome.features.mcp.title")}
                desc={t("onboarding.welcome.features.mcp.desc")}
              />
            </div>

            {/* How it works */}
            <div className="rounded-cohere-card bg-vault-stone border border-vault-hairline p-4 mb-6">
              <p className="text-xs font-semibold text-vault-text uppercase tracking-wider mb-2">{t("onboarding.welcome.howItWorks.title")}</p>
              <ol className="space-y-1.5 text-xs text-vault-muted">
                <li className="flex gap-2"><span className="text-vault-text font-semibold">1.</span> {t("onboarding.welcome.howItWorks.step1")}</li>
                <li className="flex gap-2"><span className="text-vault-text font-semibold">2.</span> {t("onboarding.welcome.howItWorks.step2")}</li>
                <li className="flex gap-2"><span className="text-vault-text font-semibold">3.</span> {t("onboarding.welcome.howItWorks.step3")}</li>
                <li className="flex gap-2"><span className="text-vault-text font-semibold">4.</span> {t("onboarding.welcome.howItWorks.step4")}</li>
              </ol>
            </div>

            <button
              className="btn-primary w-full py-3 text-base font-semibold"
              onClick={() => setStep("password")}
            >
              {t("onboarding.welcome.getStarted")}
            </button>
            <p className="text-center text-xs text-vault-muted mt-3">
              {t("onboarding.welcome.takesOneMin")}
            </p>
          </div>
        )}

        {/* ── STEP 2: Set Password ──────────────────────────────────────── */}
        {step === "password" && (
          <div className="animate-fadeIn">
            <div className="text-center mb-6">
              <h1 className="text-2xl font-semibold text-vault-text">{t("onboarding.password.title")}</h1>
              <p className="text-vault-muted text-sm mt-1 max-w-sm mx-auto">
                {t("onboarding.password.subtitle")}
                <span className="text-yellow-600"> {t("onboarding.password.subtitleWarning")}</span>.
              </p>
            </div>

            <div className="card">
              <form onSubmit={handleCreateVault} className="space-y-4">
                <div>
                  <label className="label">{t("onboarding.password.masterPassword")}</label>
                  <div className="relative">
                    <input
                      className="input pr-10"
                      type={showPassword ? "text" : "password"}
                      placeholder={t("onboarding.password.placeholder")}
                      value={password}
                      onChange={(e) => { setPassword(e.target.value); setError(""); }}
                      autoFocus
                      required
                    />
                    <button
                      type="button"
                      className="absolute right-3 top-1/2 -translate-y-1/2 text-vault-muted hover:text-vault-text"
                      onClick={() => setShowPassword((v) => !v)}
                      tabIndex={-1}
                    >
                      {showPassword ? (
                        <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                            d="M13.875 18.825A10.05 10.05 0 0112 19c-4.478 0-8.268-2.943-9.543-7a9.97 9.97 0 011.563-3.029m5.858.908a3 3 0 114.243 4.243M9.878 9.878l4.242 4.242M9.88 9.88l-3.29-3.29m7.532 7.532l3.29 3.29M3 3l3.59 3.59m0 0A9.953 9.953 0 0112 5c4.478 0 8.268 2.943 9.543 7a10.025 10.025 0 01-4.132 5.411m0 0L21 21" />
                        </svg>
                      ) : (
                        <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                            d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                            d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z" />
                        </svg>
                      )}
                    </button>
                  </div>

                  {/* Strength meter */}
                  {password.length > 0 && (
                    <div className="mt-2">
                      <div className="flex gap-1 mb-1">
                        {[1, 2, 3, 4].map((i) => (
                          <div
                            key={i}
                            className={`h-1 flex-1 rounded-full transition-all duration-200 ${
                              strength.score >= i + 1
                                ? strength.color
                                : "bg-vault-border"
                            }`}
                          />
                        ))}
                      </div>
                      <p className={`text-xs ${
                        strength.label === "Weak" ? "text-red-600" :
                        strength.label === "Fair" ? "text-yellow-600" :
                        strength.label === "Good" ? "text-blue-600" :
                        "text-green-600"
                      }`}>
                        {strength.label === "Weak" ? t("onboarding.password.strength.weak") :
                         strength.label === "Fair" ? t("onboarding.password.strength.fair") :
                         strength.label === "Good" ? t("onboarding.password.strength.good") :
                         t("onboarding.password.strength.strong")}
                      </p>
                    </div>
                  )}
                </div>

                <div>
                  <label className="label">{t("onboarding.password.confirmPassword")}</label>
                  <input
                    className={`input ${
                      confirmPassword && confirmPassword !== password
                        ? "border-red-600"
                        : confirmPassword && confirmPassword === password
                        ? "border-green-600"
                        : ""
                    }`}
                    type={showPassword ? "text" : "password"}
                    placeholder={t("onboarding.password.confirmPlaceholder")}
                    value={confirmPassword}
                    onChange={(e) => { setConfirmPassword(e.target.value); setError(""); }}
                    required
                  />
                  {confirmPassword && confirmPassword !== password && (
                    <p className="text-xs text-red-600 mt-1">{t("onboarding.password.mismatch")}</p>
                  )}
                </div>

                {/* Tips */}
                <div className="rounded-lg bg-white border border-vault-border p-3 text-xs text-vault-muted space-y-1">
                  <p className="font-medium text-vault-text mb-1">{t("onboarding.password.tips.title")}</p>
                  <p>{t("onboarding.password.tips.tip1")}</p>
                  <p>{t("onboarding.password.tips.tip2")}</p>
                  <p>{t("onboarding.password.tips.tip3")} <span className="font-mono text-vault-text">correct-horse-battery</span></p>
                  <p>{t("onboarding.password.tips.tip4")}</p>
                </div>

                {error && (
                  <div className="alert-error text-sm">
                    {error}
                  </div>
                )}

                <div className="flex gap-2 pt-1">
                  <button
                    type="button"
                    className="btn-secondary flex-1"
                    onClick={() => setStep("welcome")}
                  >
                    ← {t("common.back")}
                  </button>
                  <button
                    type="submit"
                    className="btn-primary flex-1"
                    disabled={loading || !password || !confirmPassword || password !== confirmPassword}
                  >
                    {loading ? t("onboarding.password.creating") : t("onboarding.password.createVault")}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* ── STEP 3: Recovery Phrase ───────────────────────────────────── */}
        {step === "recovery" && (
          <div className="animate-fadeIn">
            <div className="text-center mb-6">
              <h1 className="text-2xl font-semibold text-vault-text">{t("onboarding.recovery.title")}</h1>
              <p className="text-vault-muted text-sm mt-1 max-w-sm mx-auto">
                {t("onboarding.recovery.subtitle")} <span className="text-yellow-600 font-medium">{t("onboarding.recovery.subtitleOnlyWay")}</span> {t("onboarding.recovery.subtitleCont")}
              </p>
            </div>

            <div className="card space-y-5">
              {/* Warning */}
              <div className="flex gap-3 p-3 rounded-cohere-card bg-amber-50 border border-amber-200">
                <svg className="w-5 h-5 text-amber-600 flex-shrink-0 mt-0.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                    d="M12 9v3.75m-9.303 3.376c-.866 1.5.217 3.374 1.948 3.374h14.71c1.73 0 2.813-1.874 1.948-3.374L13.949 3.378c-.866-1.5-3.032-1.5-3.898 0L2.697 16.126zM12 15.75h.007v.008H12v-.008z" />
                </svg>
                <div className="text-xs text-amber-700 space-y-1">
                  <p className="font-semibold">{t("onboarding.recovery.warning.title")}</p>
                  <p>{t("onboarding.recovery.warning.desc")}</p>
                </div>
              </div>

              {/* Recovery phrase grid */}
              <div>
                <p className="text-xs text-vault-muted mb-2 font-medium">{t("onboarding.recovery.phraseLabel")}</p>
                <div className="grid grid-cols-3 gap-1.5">
                  {recoveryPhrase.split(" ").map((word, i) => (
                    <div
                      key={i}
                      className="flex items-center gap-1.5 bg-white border border-vault-border rounded-lg px-2.5 py-1.5"
                    >
                      <span className="text-vault-muted text-[10px] w-4 text-right shrink-0 font-mono">
                        {i + 1}.
                      </span>
                      <span className="text-vault-text text-xs font-mono">{word}</span>
                    </div>
                  ))}
                </div>
              </div>

              {/* Where to store it */}
              <div className="rounded-lg bg-white border border-vault-border p-3 text-xs text-vault-muted space-y-1.5">
                <p className="font-medium text-vault-text">{t("onboarding.recovery.whereToStore.title")}</p>
                <p>{t("onboarding.recovery.whereToStore.paper")}</p>
                <p>{t("onboarding.recovery.whereToStore.manager")}</p>
                <p>{t("onboarding.recovery.whereToStore.notPlain")}</p>
              </div>

              {/* Confirmation */}
              <label className="flex items-start gap-3 cursor-pointer select-none">
                <input
                  type="checkbox"
                  className="mt-0.5 w-4 h-4 rounded border-vault-border bg-white accent-vault-primary"
                  checked={phraseConfirmed}
                  onChange={(e) => {
                    setPhraseConfirmed(e.target.checked);
                    if (e.target.checked) setError("");
                  }}
                />
                <span className="text-sm text-vault-muted leading-relaxed">
                  {t("onboarding.recovery.confirm")}
                </span>
              </label>

              {error && (
                <div className="alert-error text-sm">
                  {error}
                </div>
              )}

              <button
                className={`btn-primary w-full py-3 font-semibold transition-all ${
                  !phraseConfirmed ? "opacity-50 cursor-not-allowed" : ""
                }`}
                onClick={handleProceedFromRecovery}
              >
                {t("onboarding.recovery.proceed")}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
