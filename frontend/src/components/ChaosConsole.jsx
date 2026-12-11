import { useState } from 'react';
import axios from 'axios';
import { Terminal, Pause, Play, Square, RotateCw, Trash2, FileText } from 'lucide-react';
import { API_BASE } from '../App';

function renderInline(text) {
  const parts = text.split(/(`[^`]+`|\*\*[^*]+\*\*)/g);
  return parts.map((part, idx) => {
    if (part.startsWith('**') && part.endsWith('**')) {
      return (
        <strong key={idx} className="font-semibold text-white">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith('`') && part.endsWith('`')) {
      return (
        <code key={idx} className="px-1 py-0.5 rounded bg-slate-900/90 text-blue-300 font-mono text-[11px]">
          {part.slice(1, -1)}
        </code>
      );
    }
    return part;
  });
}

function FormattedMessage({ message }) {
  const lines = (message || '').split('\n');
  return (
    <div className="space-y-1 text-xs leading-relaxed">
      {lines.map((raw, i) => {
        const line = raw.trim();
        if (!line || line === '---') {
          return <div key={i} className="h-1" />;
        }
        if (line.startsWith('### ') || line.startsWith('#### ')) {
          const title = line.replace(/^#{3,4}\s+/, '');
          return (
            <div key={i} className="font-semibold text-amber-200 pt-1">
              {renderInline(title)}
            </div>
          );
        }
        if (line.startsWith('* ') || line.startsWith('- ')) {
          return (
            <div key={i} className="flex gap-1.5 pl-1">
              <span className="text-slate-400">•</span>
              <span className="flex-1">{renderInline(line.slice(2))}</span>
            </div>
          );
        }
        return <div key={i}>{renderInline(line)}</div>;
      })}
    </div>
  );
}

export default function ChaosConsole({
  repoActive,
  statusData,
  selectedService,
  onSelectService,
  chaosLogs,
  onClearLogs,
  onUpdate,
  onLog,
  onBanner,
}) {
  const [logState, setLogState] = useState({ service: null, text: '' });
  const [loadingChaos, setLoadingChaos] = useState(false);

  const services = Object.keys(statusData?.topology || {});
  const serviceLogs = logState.service === selectedService ? logState.text : '';

  const handleInject = async (action) => {
    if (!selectedService) return;
    setLoadingChaos(true);
    try {
      const res = await axios.post(`${API_BASE}/api/inject-chaos`, {
        service_name: selectedService,
        action,
      });
      const verbMap = {
        pause: 'Paused',
        unpause: 'Resumed',
        kill: 'Stopped',
        restart: 'Restarted',
      };
      onLog(
        'Manual Chaos',
        `${verbMap[action] || action} '${selectedService}' — status is now ${res.data.new_status || 'updated'}.`,
        action === 'unpause' || action === 'restart' ? 'success' : 'agent'
      );
      onUpdate();
    } catch (err) {
      const detail = err.response?.data?.detail || err.message;
      onLog('Manual Chaos', `Could not ${action} '${selectedService}': ${detail}`, 'error');
      onBanner('error', detail);
    } finally {
      setLoadingChaos(false);
    }
  };

  const handleFetchLogs = async () => {
    if (!selectedService) return;
    try {
      const res = await axios.get(`${API_BASE}/api/logs/${selectedService}?tail=35`);
      setLogState({ service: selectedService, text: res.data.logs || '(no logs emitted)' });
    } catch (err) {
      const detail = err.response?.data?.detail || err.message;
      setLogState({ service: selectedService, text: `Error fetching logs: ${detail}` });
    }
  };

  return (
    <aside className="w-96 bg-slate-900 border-l border-slate-800 flex flex-col h-full">
      {repoActive && (
        <div className="p-3 border-b border-slate-800 space-y-2.5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Service Inspector
            </span>
            <select
              value={selectedService || ''}
              onChange={(e) => onSelectService(e.target.value || null)}
              className="px-2 py-1 bg-slate-800 border border-slate-700 rounded text-xs text-slate-200"
            >
              <option value="">Select a node...</option>
              {services.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </div>

          {selectedService ? (
            <div className="space-y-2">
              <div className="grid grid-cols-4 gap-1.5">
                <button
                  onClick={() => handleInject('pause')}
                  disabled={loadingChaos}
                  className="px-2 py-1.5 bg-amber-600/20 hover:bg-amber-600/30 border border-amber-500/40 text-amber-300 rounded text-[11px] font-medium flex items-center justify-center gap-1 cursor-pointer"
                >
                  <Pause className="w-3 h-3" /> Pause
                </button>
                <button
                  onClick={() => handleInject('unpause')}
                  disabled={loadingChaos}
                  className="px-2 py-1.5 bg-emerald-600/20 hover:bg-emerald-600/30 border border-emerald-500/40 text-emerald-300 rounded text-[11px] font-medium flex items-center justify-center gap-1 cursor-pointer"
                >
                  <Play className="w-3 h-3" /> Resume
                </button>
                <button
                  onClick={() => handleInject('kill')}
                  disabled={loadingChaos}
                  className="px-2 py-1.5 bg-red-600/20 hover:bg-red-600/30 border border-red-500/40 text-red-300 rounded text-[11px] font-medium flex items-center justify-center gap-1 cursor-pointer"
                >
                  <Square className="w-3 h-3" /> Stop
                </button>
                <button
                  onClick={() => handleInject('restart')}
                  disabled={loadingChaos}
                  className="px-2 py-1.5 bg-blue-600/20 hover:bg-blue-600/30 border border-blue-500/40 text-blue-300 rounded text-[11px] font-medium flex items-center justify-center gap-1 cursor-pointer"
                >
                  <RotateCw className="w-3 h-3" /> Restart
                </button>
              </div>

              <button
                onClick={handleFetchLogs}
                className="w-full py-1.5 bg-slate-800 hover:bg-slate-700 border border-slate-700 rounded text-xs text-slate-200 flex items-center justify-center gap-1.5 cursor-pointer"
              >
                <FileText className="w-3.5 h-3.5" />
                <span>Fetch {selectedService} Container Logs</span>
              </button>

              {serviceLogs && (
                <pre className="bg-slate-950 border border-slate-800 rounded p-2 text-[10px] font-mono text-slate-300 max-h-36 overflow-auto whitespace-pre-wrap">
                  {serviceLogs}
                </pre>
              )}
            </div>
          ) : (
            <p className="text-[11px] text-slate-500">
              Click any service node in the topology graph to inject faults or inspect logs.
            </p>
          )}
        </div>
      )}

      <div className="px-3 py-2 border-b border-slate-800 flex items-center justify-between">
        <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-400">
          <Terminal className="w-3.5 h-3.5" />
          <span>Chaos Event &amp; Agent Log</span>
        </div>
        {chaosLogs.length > 0 && (
          <button
            onClick={onClearLogs}
            className="text-[11px] text-slate-400 hover:text-white flex items-center gap-1 cursor-pointer"
          >
            <Trash2 className="w-3 h-3" /> Clear
          </button>
        )}
      </div>

      <div className="flex-1 overflow-y-auto p-3 space-y-2.5">
        {chaosLogs.length === 0 ? (
          <p className="text-xs text-slate-500">
            No chaos events yet. Load a stack and run the Chaos Agent or click a node to inject faults.
          </p>
        ) : (
          chaosLogs.map((entry) => (
            <div
              key={entry.id}
              className={`p-2.5 rounded-lg border text-xs space-y-1.5 ${
                entry.level === 'error'
                  ? 'bg-red-950/40 border-red-800/60 text-red-200'
                  : entry.level === 'agent'
                  ? 'bg-amber-950/30 border-amber-700/50 text-amber-100'
                  : entry.level === 'success'
                  ? 'bg-emerald-950/30 border-emerald-800/50 text-emerald-100'
                  : 'bg-slate-800/60 border-slate-700 text-slate-200'
              }`}
            >
              <div className="flex items-center justify-between text-[10px] opacity-75">
                <span className="font-semibold uppercase">{entry.source}</span>
                <span>{entry.timestamp}</span>
              </div>
              <FormattedMessage message={entry.message} />
            </div>
          ))
        )}
      </div>
    </aside>
  );
}
