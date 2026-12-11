import { useState } from 'react';
import axios from 'axios';
import { Play, RefreshCw, GitBranch, ShieldAlert, FolderOpen, Square } from 'lucide-react';
import { API_BASE } from '../App';

export default function ControlPanel({
  statusData,
  workspaces,
  onUpdate,
  onLog,
  onBanner,
  onLoadWorkspace,
}) {
  const [repoUrl, setRepoUrl] = useState('');
  const [selectedWorkspace, setSelectedWorkspace] = useState('');
  const [goal, setGoal] = useState('Find architectural bottlenecks and cascading failure points.');
  const [agentMode, setAgentMode] = useState('auto');
  const [loadingAction, setLoadingAction] = useState(null);

  const repoActive = Boolean(statusData.repo_name);
  const dockerAvailable = statusData.docker?.available !== false;

  const handleAnalyze = async () => {
    if (!repoUrl.trim()) {
      onBanner('error', 'Please enter a GitHub repository URL.');
      return;
    }
    setLoadingAction('analyze');
    onBanner('info', 'Cloning repository and spinning up Docker Compose stack...');
    try {
      const res = await axios.post(`${API_BASE}/api/analyze-repo`, { repo_url: repoUrl.trim() });
      onLog('System', `Analyzed '${res.data.repo_name}'. Services: ${res.data.services.join(', ')}`, 'success');
      onBanner('success', `Stack '${res.data.repo_name}' cloned and started.`);
      onUpdate();
    } catch (err) {
      const detail = err.response?.data?.detail || err.message;
      onLog('System', `Analyze error: ${detail}`, 'error');
      onBanner('error', detail);
    } finally {
      setLoadingAction(null);
    }
  };

  const handleWorkspaceClick = async () => {
    const target = selectedWorkspace || workspaces[0];
    if (!target) return;
    setLoadingAction('workspace');
    try {
      await onLoadWorkspace(target);
    } finally {
      setLoadingAction(null);
    }
  };

  const handleRunChaos = async () => {
    setLoadingAction('chaos');
    onBanner('info', 'Chaos Agent is analyzing topology and injecting faults...');
    try {
      const res = await axios.post(`${API_BASE}/api/run-chaos`, { goal, mode: agentMode });
      const labelMap = {
        gemini: 'Chaos Agent (Gemini)',
        heuristic: 'Chaos Agent (Heuristic)',
      };
      const label = labelMap[res.data.mode] || 'Chaos Agent';
      onLog(label, res.data.log, 'agent');
      onBanner('success', `Chaos Agent (${res.data.mode || agentMode}) experiment finished.`);
      onUpdate();
    } catch (err) {
      const detail = err.response?.data?.detail || err.message;
      onLog('Chaos Agent', `Error: ${detail}`, 'error');
      onBanner('error', detail);
    } finally {
      setLoadingAction(null);
    }
  };

  const handleTeardown = async () => {
    setLoadingAction('teardown');
    try {
      await axios.post(`${API_BASE}/api/teardown`);
      onLog('System', `Tore down stack '${statusData.repo_name}'.`, 'info');
      onBanner('info', 'Environment torn down.');
      setRepoUrl('');
      onUpdate();
    } catch (err) {
      const detail = err.response?.data?.detail || err.message;
      onBanner('error', `Teardown failed: ${detail}`);
    } finally {
      setLoadingAction(null);
    }
  };

  return (
    <div className="bg-slate-900 border-b border-slate-800 px-4 py-3 flex flex-wrap items-center justify-between gap-3 text-white">
      <div className="flex items-center space-x-3">
        <ShieldAlert className="w-7 h-7 text-red-500 animate-pulse shrink-0" />
        <div>
          <h1 className="text-lg font-bold tracking-wide leading-tight">
            AI Chaos Agent &amp; Resiliency Studio
          </h1>
          <div className="flex items-center gap-2 text-[11px] text-slate-400">
            <span
              className={`inline-block w-2 h-2 rounded-full ${
                dockerAvailable ? 'bg-emerald-400' : 'bg-red-500'
              }`}
            />
            <span>{dockerAvailable ? 'Docker Engine Ready' : 'Docker Unavailable'}</span>
            {repoActive && (
              <span className="px-2 py-0.5 rounded bg-slate-800 text-blue-300 border border-slate-700">
                Active: {statusData.repo_name}
              </span>
            )}
          </div>
        </div>
      </div>

      {!repoActive ? (
        <div className="flex flex-wrap items-center gap-2 flex-1 justify-end">
          <div className="relative flex-1 min-w-[240px] max-w-md">
            <GitBranch className="absolute left-3 top-2.5 w-4 h-4 text-slate-400" />
            <input
              type="text"
              placeholder="Paste Docker-Compose GitHub URL..."
              value={repoUrl}
              onChange={(e) => setRepoUrl(e.target.value)}
              className="w-full pl-9 pr-3 py-2 bg-slate-800 border border-slate-700 rounded-lg focus:outline-none focus:border-blue-500 text-xs"
            />
          </div>
          <button
            onClick={handleAnalyze}
            disabled={loadingAction !== null}
            className="px-3.5 py-2 bg-blue-600 hover:bg-blue-500 text-xs font-semibold rounded-lg transition flex items-center space-x-1.5 disabled:opacity-50 cursor-pointer"
          >
            {loadingAction === 'analyze' ? (
              <RefreshCw className="w-4 h-4 animate-spin" />
            ) : (
              <span>Analyze &amp; Spin Up</span>
            )}
          </button>

          {workspaces.length > 0 && (
            <div className="flex items-center gap-1.5 pl-2 border-l border-slate-700">
              <select
                value={selectedWorkspace || workspaces[0]}
                onChange={(e) => setSelectedWorkspace(e.target.value)}
                className="px-2.5 py-2 bg-slate-800 border border-slate-700 rounded-lg text-xs text-slate-200 focus:outline-none"
              >
                {workspaces.map((ws) => (
                  <option key={ws} value={ws}>
                    {ws}
                  </option>
                ))}
              </select>
              <button
                onClick={handleWorkspaceClick}
                disabled={loadingAction !== null}
                className="px-3 py-2 bg-slate-700 hover:bg-slate-600 text-xs font-semibold rounded-lg transition flex items-center space-x-1.5 disabled:opacity-50 cursor-pointer"
              >
                {loadingAction === 'workspace' ? (
                  <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <FolderOpen className="w-3.5 h-3.5" />
                )}
                <span>Load Local</span>
              </button>
            </div>
          )}
        </div>
      ) : (
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={agentMode}
            onChange={(e) => setAgentMode(e.target.value)}
            title="Agent execution mode"
            className="px-2.5 py-2 bg-slate-800 border border-slate-700 rounded-lg text-xs text-slate-200 focus:outline-none"
          >
            <option value="auto">Auto (Gemini / Heuristic)</option>
            <option value="gemini">Gemini (gemini-3.5-flash-lite)</option>
            <option value="heuristic">Heuristic (No API Key)</option>
          </select>
          <input
            type="text"
            value={goal}
            onChange={(e) => setGoal(e.target.value)}
            placeholder="Agent goal..."
            className="px-3 py-2 bg-slate-800 border border-slate-700 rounded-lg text-xs w-64 focus:outline-none focus:border-red-500"
          />
          <button
            onClick={handleRunChaos}
            disabled={loadingAction !== null}
            className="px-3.5 py-2 bg-red-600 hover:bg-red-500 text-xs font-semibold rounded-lg transition flex items-center space-x-1.5 shadow-lg shadow-red-900/40 disabled:opacity-50 cursor-pointer"
          >
            {loadingAction === 'chaos' ? (
              <RefreshCw className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Play className="w-3.5 h-3.5" />
            )}
            <span>Run Chaos Agent</span>
          </button>
          <button
            onClick={handleTeardown}
            disabled={loadingAction !== null}
            className="px-3.5 py-2 bg-slate-800 hover:bg-slate-700 border border-slate-600 text-xs font-semibold rounded-lg transition flex items-center space-x-1.5 disabled:opacity-50 cursor-pointer"
          >
            <Square className="w-3.5 h-3.5 text-red-400" />
            <span>Teardown</span>
          </button>
        </div>
      )}
    </div>
  );
}
