import { useEffect, useState } from "react";
import { api } from "./api/client";
import { Sidebar } from "./components/Sidebar";
import { TopBar } from "./components/TopBar";
import { BodyPage } from "./pages/BodyPage";
import { DataHubPage } from "./pages/DataHubPage";
import { FitnessCardioPage } from "./pages/FitnessCardioPage";
import { OverviewPage } from "./pages/OverviewPage";
import { RadarPage } from "./pages/RadarPage";
import { SleepPage } from "./pages/SleepPage";
import { StressPage } from "./pages/StressPage";
import type { BootstrapResponse, NavTab, RangeKey } from "./types/health";

export function App() {
  const [activeTab, setActiveTab] = useState<NavTab>("overview");
  const [range, setRange] = useState<RangeKey>("1y");
  const [theme, setTheme] = useState<"light" | "dark">(() => {
    const saved = localStorage.getItem("vitalis_theme");
    return saved === "dark" ? "dark" : "light";
  });
  const [boot, setBoot] = useState<BootstrapResponse | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("vitalis_theme", theme);
  }, [theme]);

  const loadBootstrap = () => {
    api.bootstrap().then(setBoot).catch(() => {});
  };

  useEffect(() => {
    loadBootstrap();
  }, [refreshTick]);

  // Attach PySide6 QWebChannel if running inside desktop QWebEngineView
  useEffect(() => {
    const initChannel = () => {
      if (window.qt?.webChannelTransport && window.QWebChannel) {
        new window.QWebChannel(window.qt.webChannelTransport, (channel: any) => {
          window.__vitalisBridge = channel.objects.vitalisBridge;
        });
      }
    };
    if (window.QWebChannel) {
      initChannel();
    } else {
      const s = document.createElement("script");
      s.src = "qrc:///qtwebchannel/qwebchannel.js";
      s.onload = initChannel;
      s.onerror = () => {};
      document.head.appendChild(s);
    }
  }, []);

  const triggerRefresh = () => setRefreshTick((x) => x + 1);

  return (
    <div className="app-shell">
      <Sidebar
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        maxDay={boot?.date_bounds?.max_day}
        totalHrSamples={boot?.counts?.hr_samples}
      />

      <main className="main-area">
        <TopBar
          activeTab={activeTab}
          range={range}
          onChangeRange={setRange}
          theme={theme}
          onToggleTheme={() => setTheme((t) => (t === "light" ? "dark" : "light"))}
          onQuickSync={() => setActiveTab("datahub")}
        />

        <div className="page-scroll" key={`${activeTab}-${refreshTick}`}>
          {activeTab === "overview" && (
            <OverviewPage range={range} theme={theme} onNavigate={setActiveTab} />
          )}
          {activeTab === "body" && (
            <BodyPage range={range} theme={theme} onDataChanged={triggerRefresh} />
          )}
          {activeTab === "sleep" && <SleepPage range={range} theme={theme} />}
          {activeTab === "stress" && <StressPage range={range} theme={theme} />}
          {activeTab === "radar" && <RadarPage range={range} theme={theme} />}
          {activeTab === "fitness" && <FitnessCardioPage range={range} theme={theme} />}
          {activeTab === "datahub" && <DataHubPage onImportComplete={triggerRefresh} />}
        </div>
      </main>
    </div>
  );
}

export default App;
