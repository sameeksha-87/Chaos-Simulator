import { useCallback, useEffect, useState } from 'react';
import axios from 'axios';
import ControlPanel from './components/ControlPanel';
import TopologyGraph from './components/TopologyGraph';
import ChaosConsole from './components/ChaosConsole';

export const API_BASE = 'http://127.0.0.1:8000';

export default function App() {
  const [refreshKey, setRefreshKey] = useState(0);
  const [statusData, setStatusData] = useState({
    repo_name: null,
    topology: {},
    containers: [],
    docker: { available: true, error: null },
  });
  const [workspaces, setWorkspaces] = useState([]);
  const [selectedService, setSelectedService] = useState(null);
  const [chaosLogs, setChaosLogs] = useState([]);
  const [banner, setBanner] = useState(null);

  const triggerRefresh = useCallback(() => {
    setRefreshKey((prev) => prev + 1);
  }, []);

  const appendLog = useCallback((source, message, level = 'info') => {
    const timestamp = new Date().toLocaleTimeString();
    setChaosLogs((prev) => [{ id: `${Date.now()}-${Math.random()}`, timestamp, source, message, level }, ...prev]);
  }, []);

  const showBanner = useCallback((type, text) => {
    setBanner({ type, text });
  }, []);

  useEffect(() => {
    axios
      .get(`${API_BASE}/api/workspaces`)
      .then((res) => setWorkspaces(res.data.workspaces || []))
      .catch(() => {});
  }, [refreshKey]);

  useEffect(() => {
    let active = true;
    const fetchStatus = async () => {
      try {
        const res = await axios.get(`${API_BASE}/api/status`);
        if (!active) return;
        setStatusData(res.data);
        if (!res.data.repo_name) {
          setSelectedService(null);
        }
      } catch {
        if (!active) return;
        setStatusData((prev) => ({
          ...prev,
          docker: { available: false, error: 'Backend API unreachable at 127.0.0.1:8000' },
        }));
      }
    };

    fetchStatus();
    const interval = setInterval(fetchStatus, 3000);
    return () => {
      active = false;
      clearInterval(interval);
    };
  }, [refreshKey]);

  const handleLoadWorkspace = async (repoName) => {
    try {
      showBanner('info', `Building and starting '${repoName}' containers...`);
      const res = await axios.post(`${API_BASE}/api/load-workspace`, { repo_name: repoName });
      appendLog('System', `Loaded workspace '${res.data.repo_name}' with services: ${res.data.services.join(', ')}`, 'success');
      showBanner('success', `Stack '${res.data.repo_name}' is running.`);
      triggerRefresh();
    } catch (err) {
      const detail = err.response?.data?.detail || err.message;
      appendLog('System', `Failed to load '${repoName}': ${detail}`, 'error');
      showBanner('error', detail);
    }
  };

  return (
    <div className="flex flex-col h-screen w-screen bg-slate-950 text-white overflow-hidden">
      <ControlPanel
        statusData={statusData}
        workspaces={workspaces}
        onUpdate={triggerRefresh}
        onLog={appendLog}
        onBanner={showBanner}
        onLoadWorkspace={handleLoadWorkspace}
      />

      {banner && (
        <div
          className={`px-4 py-2 text-xs font-medium flex items-center justify-between border-b ${
            banner.type === 'error'
              ? 'bg-red-950/70 border-red-800 text-red-200'
              : banner.type === 'success'
              ? 'bg-emerald-950/70 border-emerald-800 text-emerald-200'
              : 'bg-blue-950/70 border-blue-800 text-blue-200'
          }`}
        >
          <span>{banner.text}</span>
          <button
            onClick={() => setBanner(null)}
            className="ml-4 opacity-75 hover:opacity-100 underline cursor-pointer"
          >
            Dismiss
          </button>
        </div>
      )}

      <div className="flex-1 flex min-h-0 relative">
        <div className="flex-1 h-full relative">
          <TopologyGraph
            statusData={statusData}
            workspaces={workspaces}
            selectedService={selectedService}
            onSelectService={setSelectedService}
            onLoadWorkspace={handleLoadWorkspace}
          />
        </div>

        <ChaosConsole
          repoActive={Boolean(statusData.repo_name)}
          statusData={statusData}
          selectedService={selectedService}
          onSelectService={setSelectedService}
          chaosLogs={chaosLogs}
          onClearLogs={() => setChaosLogs([])}
          onUpdate={triggerRefresh}
          onLog={appendLog}
          onBanner={showBanner}
        />
      </div>
    </div>
  );
}
