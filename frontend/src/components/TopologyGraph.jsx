import { useEffect, useRef } from 'react';
import ReactFlow, { Background, Controls, MarkerType, useEdgesState, useNodesState } from 'reactflow';
import 'reactflow/dist/style.css';
import { Server, Layers } from 'lucide-react';

function matchContainer(containers, serviceName) {
  const lower = serviceName.toLowerCase();
  return (
    containers.find((c) => (c.service || '').toLowerCase() === lower) ||
    containers.find((c) => (c.name || '').toLowerCase().includes(lower))
  );
}

function getStatusColors(status, isSelected) {
  if (status === 'paused') {
    return {
      bg: '#451a03',
      border: isSelected ? '#fbbf24' : '#f59e0b',
      shadow: '0 0 18px rgba(245, 158, 11, 0.45)',
      badge: 'bg-amber-500/20 text-amber-300 border-amber-500/40',
    };
  }
  if (status === 'exited' || status === 'dead' || status === 'missing') {
    return {
      bg: '#450a0a',
      border: isSelected ? '#fca5a5' : '#ef4444',
      shadow: '0 0 18px rgba(239, 68, 68, 0.55)',
      badge: 'bg-red-500/20 text-red-300 border-red-500/40',
    };
  }
  return {
    bg: '#0f172a',
    border: isSelected ? '#60a5fa' : '#3b82f6',
    shadow: isSelected ? '0 0 18px rgba(59, 130, 246, 0.5)' : '0 4px 12px rgba(0,0,0,0.35)',
    badge: 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40',
  };
}

export default function TopologyGraph({
  statusData,
  workspaces,
  selectedService,
  onSelectService,
  onLoadWorkspace,
}) {
  const [nodes, setNodes, onNodesChange] = useNodesState([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);
  const positionsRef = useRef({});

  useEffect(() => {
    const topology = statusData?.topology || {};
    const serviceKeys = Object.keys(topology);

    if (!statusData?.repo_name || serviceKeys.length === 0) {
      positionsRef.current = {};
      setNodes([]);
      setEdges([]);
      return;
    }

    const containers = statusData.containers || [];
    const statusByService = {};

    const nextNodes = serviceKeys.map((service, index) => {
      const matched = matchContainer(containers, service);
      const containerStatus = matched?.status || 'missing';
      statusByService[service] = containerStatus;
      const isSelected = selectedService === service;
      const colors = getStatusColors(containerStatus, isSelected);
      const ports = topology[service]?.ports || [];

      const defaultPos = {
        x: 80 + 280 * (index % 3),
        y: 80 + 180 * Math.floor(index / 3),
      };
      const pos = positionsRef.current[service] || defaultPos;

      return {
        id: service,
        position: pos,
        data: {
          label: (
            <div className="text-left space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <span className="font-bold text-sm tracking-wide text-white uppercase">
                  {service}
                </span>
                <span className={`text-[10px] px-1.5 py-0.5 rounded border uppercase ${colors.badge}`}>
                  {containerStatus}
                </span>
              </div>
              {matched?.name && (
                <div className="text-[10px] text-slate-400 truncate max-w-[180px]">
                  {matched.name}
                </div>
              )}
              {ports.length > 0 && (
                <div className="text-[10px] text-blue-300 font-mono">
                  Ports: {ports.join(', ')}
                </div>
              )}
            </div>
          ),
        },
        style: {
          background: colors.bg,
          color: '#fff',
          border: `2px solid ${colors.border}`,
          borderRadius: '12px',
          padding: '10px 12px',
          width: 215,
          boxShadow: colors.shadow,
          cursor: 'pointer',
        },
      };
    });

    const nextEdges = [];
    serviceKeys.forEach((service) => {
      const deps = topology[service]?.depends_on || [];
      deps.forEach((dep) => {
        if (!serviceKeys.includes(dep)) return;
        const depStatus = statusByService[dep];
        const broken = depStatus === 'paused' || depStatus === 'exited' || depStatus === 'dead';
        nextEdges.push({
          id: `${dep}->${service}`,
          source: dep,
          target: service,
          animated: !broken,
          label: broken ? 'faulted' : 'depends_on',
          labelStyle: { fill: broken ? '#f87171' : '#94a3b8', fontSize: 10 },
          labelBgStyle: { fill: '#020617', fillOpacity: 0.85 },
          markerEnd: {
            type: MarkerType.ArrowClosed,
            color: broken ? '#ef4444' : '#64748b',
          },
          style: {
            stroke: broken ? '#ef4444' : '#64748b',
            strokeWidth: 2,
            strokeDasharray: broken ? '6 4' : undefined,
          },
        });
      });
    });

    setNodes(nextNodes);
    setEdges(nextEdges);
  }, [statusData, selectedService, setNodes, setEdges]);

  const handleNodesChange = (changes) => {
    changes.forEach((c) => {
      if (c.type === 'position' && c.position) {
        positionsRef.current[c.id] = c.position;
      }
    });
    onNodesChange(changes);
  };

  if (!statusData?.repo_name) {
    return (
      <div className="w-full h-full bg-slate-950 flex flex-col items-center justify-center p-6 text-center">
        <div className="max-w-md bg-slate-900/90 border border-slate-800 rounded-2xl p-6 space-y-4 shadow-xl">
          <div className="w-12 h-12 rounded-xl bg-blue-500/10 border border-blue-500/30 flex items-center justify-center mx-auto">
            <Layers className="w-6 h-6 text-blue-400" />
          </div>
          <h2 className="text-lg font-semibold text-white">No Active Microservice Stack</h2>
          <p className="text-xs text-slate-400 leading-relaxed">
            Paste a GitHub repository URL containing a <code className="text-slate-200">docker-compose.yml</code>{' '}
            above, or launch a pre-loaded workspace stack to visualize dependencies and inject chaos.
          </p>
          {workspaces.length > 0 && (
            <button
              onClick={() => onLoadWorkspace(workspaces[0])}
              className="inline-flex items-center space-x-2 px-4 py-2 bg-blue-600 hover:bg-blue-500 text-xs font-semibold rounded-lg transition cursor-pointer"
            >
              <Server className="w-4 h-4" />
              <span>Launch {workspaces[0]}</span>
            </button>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="w-full h-full bg-slate-950">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        onNodesChange={handleNodesChange}
        onEdgesChange={onEdgesChange}
        onNodeClick={(_, node) => onSelectService(node.id)}
        fitView
      >
        <Background color="#334155" gap={16} />
        <Controls />
      </ReactFlow>
    </div>
  );
}
