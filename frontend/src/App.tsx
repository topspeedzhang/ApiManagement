import { useEffect, useState } from "react";
import { Routes, Route, useNavigate, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";

import { vault } from "./lib/api";
import { UnlockPage } from "./pages/UnlockPage";
import { RecoveryPage } from "./pages/RecoveryPage";
import { OnboardingPage } from "./pages/OnboardingPage";
import { DashboardLayout } from "./pages/DashboardLayout";
import { KeyListPage } from "./pages/KeyListPage";
import { KeyDetailPage } from "./pages/KeyDetailPage";
import { AddKeyPage } from "./pages/AddKeyPage";
import { HealthPage } from "./pages/HealthPage";
import { SettingsPage } from "./pages/SettingsPage";
import { McpTokensPage } from "./pages/McpTokensPage";
import { CategoriesPage } from "./pages/CategoriesPage";
import { AuditLogPage } from "./pages/AuditLogPage";

type AppState = "loading" | "error" | "onboarding" | "locked" | "unlocked";

export function App() {
  const { t } = useTranslation();
  const [appState, setAppState] = useState<AppState>("loading");
  // Auto-lock minutes: loaded from backend on unlock, propagated to useIdleLock
  const [autoLockMinutes, setAutoLockMinutes] = useState(15);
  const navigate = useNavigate();
  const location = useLocation();

  function loadSettings() {
    vault.getSettings().then((s) => setAutoLockMinutes(s.auto_lock_minutes)).catch(() => {});
  }

  useEffect(() => {
    vault.status()
      .then(({ initialized, unlocked }) => {
        if (!initialized) {
          setAppState("onboarding");
          navigate("/onboarding", { replace: true });
        } else if (unlocked) {
          loadSettings();
          setAppState("unlocked");
          if (
            location.pathname === "/" ||
            location.pathname === "/unlock" ||
            location.pathname === "/recovery"
          ) {
            navigate("/dashboard/keys", { replace: true });
          }
        } else {
          setAppState("locked");
          navigate("/unlock", { replace: true });
        }
      })
      .catch(() => setAppState("error"));
  }, []);

  function handleUnlocked() {
    loadSettings();
    setAppState("unlocked");
    navigate("/dashboard/keys", { replace: true });
  }

  function handleLock() {
    vault.lock().then(() => {
      setAppState("locked");
      navigate("/unlock", { replace: true });
    });
  }

  if (appState === "loading") {
    return (
      <div className="flex items-center justify-center min-h-screen bg-vault-bg">
        <div className="text-vault-muted text-sm animate-pulse">{t("app.starting")}</div>
      </div>
    );
  }

  if (appState === "error") {
    return (
      <div className="flex items-center justify-center min-h-screen bg-vault-bg">
        <div className="text-center max-w-sm px-6">
          <div className="inline-flex items-center justify-center w-14 h-14 rounded-cohere-card bg-red-50 border border-red-200 mb-5">
            <svg className="w-7 h-7 text-vault-danger" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5}
                d="M12 9v3.75m9-.75a9 9 0 11-18 0 9 9 0 0118 0zm-9 3.75h.008v.008H12v-.008z" />
            </svg>
          </div>
          <h2 className="text-lg font-semibold text-vault-text mb-2">{t("app.backendError")}</h2>
          <p className="text-sm text-vault-muted mb-5">
            {t("app.backendErrorHint")}<br />
            <code className="text-xs font-mono bg-vault-stone px-2 py-1 rounded mt-1 inline-block">
              npm run dev:all
            </code>
          </p>
          <button
            className="btn-primary"
            onClick={() => {
              setAppState("loading");
              vault.status()
                .then(({ initialized, unlocked }) => {
                  if (!initialized) { setAppState("onboarding"); navigate("/onboarding", { replace: true }); }
                  else if (unlocked) { loadSettings(); setAppState("unlocked"); navigate("/dashboard/keys", { replace: true }); }
                  else { setAppState("locked"); navigate("/unlock", { replace: true }); }
                })
                .catch(() => setAppState("error"));
            }}
          >
            {t("app.retry")}
          </button>
        </div>
      </div>
    );
  }

  return (
    <Routes>
      <Route
        path="/onboarding"
        element={
          <OnboardingPage
            onComplete={() => {
              loadSettings();
              setAppState("unlocked");
              navigate("/dashboard/keys", { replace: true });
            }}
          />
        }
      />
      <Route
        path="/unlock"
        element={<UnlockPage onUnlocked={handleUnlocked} />}
      />
      <Route
        path="/recovery"
        element={<RecoveryPage onRecovered={handleUnlocked} />}
      />
      <Route
        path="/dashboard"
        element={
          <DashboardLayout
            onLock={handleLock}
            autoLockMinutes={autoLockMinutes}
            onAutoLockChange={setAutoLockMinutes}
          />
        }
      >
        <Route path="keys" element={<KeyListPage />} />
        <Route path="keys/new" element={<AddKeyPage />} />
        <Route path="keys/:id" element={<KeyDetailPage />} />
        <Route path="health" element={<HealthPage />} />
        <Route path="settings" element={<SettingsPage onAutoLockChange={setAutoLockMinutes} />} />
        <Route path="mcp-tokens" element={<McpTokensPage />} />
        <Route path="categories" element={<CategoriesPage />} />
        <Route path="audit" element={<AuditLogPage />} />
      </Route>
    </Routes>
  );
}
