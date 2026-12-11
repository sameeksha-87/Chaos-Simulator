import json
import os
import re
import time
import requests
from app.config import GEMINI_API_KEY, GEMINI_MODEL
from app.services.docker_mgr import (
    get_container_logs,
    get_containers_status,
    manipulate_container,
)

GEMINI_GENERATE_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GEMINI_FALLBACK_MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-flash-latest"]
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[mK]")


def _get_gemini_key() -> str:
    return (
        GEMINI_API_KEY
        or os.environ.get("GEMINI_API_KEY", "")
        or os.environ.get("GOOGLE_API_KEY", "")
    )


def _strip_ansi(text: str) -> str:
    return _ANSI_RE.sub("", text or "")


GEMINI_TOOL_DECLARATIONS = [
    {
        "name": "manipulate_container",
        "description": "Pause, unpause, stop (kill), or restart a microservice container to test resiliency or recover.",
        "parameters": {
            "type": "object",
            "properties": {
                "service_name": {
                    "type": "string",
                    "description": "The exact service name from the compose topology (e.g., quotes, api, frontend).",
                },
                "action": {
                    "type": "string",
                    "enum": ["pause", "unpause", "kill", "restart"],
                    "description": "The chaos or recovery action to perform.",
                },
            },
            "required": ["service_name", "action"],
        },
    },
    {
        "name": "get_containers_status",
        "description": "Inspect the current running/paused/exited status and health of all containers in the stack.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "get_container_logs",
        "description": "Fetch recent stdout/stderr logs from a microservice container to inspect errors or cascading failures.",
        "parameters": {
            "type": "object",
            "properties": {
                "service_name": {
                    "type": "string",
                    "description": "The service name whose logs you want to inspect.",
                },
                "tail": {
                    "type": "integer",
                    "description": "Number of recent log lines to fetch (default 30).",
                },
            },
            "required": ["service_name"],
        },
    },
]


def _execute_tool(name: str, args: dict, repo_name: str) -> dict:
    if name == "manipulate_container":
        return manipulate_container(args["service_name"], args["action"], repo_name)
    if name == "get_containers_status":
        return {"containers": get_containers_status(repo_name)}
    if name == "get_container_logs":
        tail = int(args.get("tail", 30))
        return get_container_logs(args["service_name"], repo_name, tail=tail)
    return {"error": f"Unknown tool: {name}"}


def _build_system_prompt(goal: str, topology: dict, containers: list[dict]) -> str:
    return f"""
You are an Autonomous SRE Chaos Engineering Agent.
Goal: "{goal}"

Service topology (dependencies & ports):
{json.dumps(topology or {}, indent=2)}

Current microservice containers:
{json.dumps(containers, indent=2)}

Instructions:
1. Identify the highest-impact dependency or bottleneck from the topology.
2. Inject a controlled fault using `manipulate_container` (prefer `pause` or `kill`).
3. Check container status or downstream logs if helpful.
4. Write a concise, plain-English summary for the user with these short sections:
   - Target & Reason: 1-2 sentences
   - Fault & Impact: 1-2 sentences on what happened
   - Recommendations: 2-3 short bullet points
   Do not include raw JSON or overly verbose boilerplate.
""".strip()


def _format_tool_summary(fn_name: str, args: dict, result: dict) -> str:
    """Turn raw tool call results into concise, readable one-line status updates."""
    if fn_name == "manipulate_container":
        svc = args.get("service_name", "unknown")
        act = args.get("action", "unknown")
        if result.get("status") == "success":
            new_st = result.get("new_status", "updated")
            verb = "Recovered" if act in ("unpause", "restart") else "Injected fault"
            return f"{verb}: '{act}' on {svc} (now {new_st})."
        return f"Failed '{act}' on {svc}: {result.get('message', 'unknown error')}."

    if fn_name == "get_containers_status":
        items = result.get("containers") or []
        if not items:
            return "Checked containers: none found."
        summary = ", ".join(
            f"{c.get('service') or c.get('name')} ({c.get('status')})"
            for c in items
        )
        return f"Checked container status: {summary}."

    if fn_name == "get_container_logs":
        svc = args.get("service_name", "unknown")
        if result.get("status") != "success":
            return f"Could not inspect logs for {svc}: {result.get('message', 'error')}."
        lines = [ln.strip() for ln in _strip_ansi(result.get("logs") or "").splitlines() if ln.strip()]
        errors = _extract_error_lines("\n".join(lines))
        if errors:
            return f"Checked {svc} logs: found {len(errors)} error(s) — {errors[0]}"
        return f"Checked {svc} logs: {len(lines)} line(s), no errors emitted yet."

    return f"Ran {fn_name}."


def _map_service_statuses(topology: dict, containers: list[dict]) -> dict[str, str]:
    statuses: dict[str, str] = {}
    all_services = list(topology.keys()) if topology else [
        c.get("service") or c["name"] for c in containers
    ]
    for svc in all_services:
        lower = svc.lower()
        matched = next(
            (c for c in containers if (c.get("service") or "").lower() == lower),
            None,
        ) or next(
            (c for c in containers if lower in (c.get("name") or "").lower()),
            None,
        )
        statuses[svc] = matched["status"] if matched else "missing"
    return statuses


def _pick_heuristic_action(goal: str) -> str:
    lower_goal = goal.lower()
    if any(word in lower_goal for word in ("kill", "stop", "terminate", "crash", "down")):
        return "kill"
    if any(word in lower_goal for word in ("restart", "reboot")):
        return "restart"
    return "pause"


def _extract_error_lines(raw_logs: str) -> list[str]:
    pattern = re.compile(
        r"(error|exception|refused|timeout|timed out|failed|unreachable|econnrefused|502|503|504)",
        re.IGNORECASE,
    )
    return [line.strip() for line in _strip_ansi(raw_logs).splitlines() if pattern.search(line)][:5]


def _run_heuristic_chaos_agent(
    goal: str,
    repo_name: str,
    topology: dict,
    containers: list[dict],
    fallback_reason: str | None = None,
) -> dict:
    """
    Built-in deterministic SRE Chaos Agent (no API key required).
    Inspects depends_on relationships, injects a fault on a critical upstream
    dependency, and checks downstream container statuses and logs.
    """
    topo = topology or {}
    statuses = _map_service_statuses(topo, containers)

    dependents_of: dict[str, list[str]] = {svc: [] for svc in statuses}
    for svc, cfg in topo.items():
        for dep in cfg.get("depends_on", []):
            if dep in dependents_of:
                dependents_of[dep].append(svc)

    running_services = [svc for svc, st in statuses.items() if st == "running"]
    actions_taken: list[dict] = []
    report: list[str] = []

    if fallback_reason:
        report.append(f"Note: {fallback_reason}")

    if not running_services:
        faulted = [svc for svc, st in statuses.items() if st in ("paused", "exited")]
        if not faulted:
            return {
                "log": "No running or recoverable containers found.",
                "actions": [],
                "mode": "heuristic",
            }
        faulted.sort(key=lambda s: len(dependents_of.get(s, [])), reverse=True)
        target_svc = faulted[0]
        result = manipulate_container(target_svc, "unpause", repo_name)
        actions_taken.append({"service": target_svc, "action": "unpause", "result": result})
        new_status = result.get("new_status", "running")
        report.append(
            f"All services were already stopped or paused. Recovered '{target_svc}' (now {new_status})."
        )
        return {"log": "\n\n".join(report), "actions": actions_taken, "mode": "heuristic"}

    lower_goal = goal.lower()
    explicit_target = next(
        (svc for svc in running_services if re.search(rf"\b{re.escape(svc.lower())}\b", lower_goal)),
        None,
    )

    if explicit_target:
        target_svc = explicit_target
        reason = f"Selected '{target_svc}' because your goal mentioned it."
    else:
        def _rank(svc: str) -> tuple[int, int, int]:
            num_deps = len(dependents_of.get(svc, []))
            has_ports = len((topo.get(svc) or {}).get("ports", []))
            is_frontend = 1 if "front" in svc.lower() else 0
            return (-num_deps, is_frontend, has_ports)

        target_svc = sorted(running_services, key=_rank)[0]
        downstream = dependents_of.get(target_svc, [])
        if downstream:
            reason = (
                f"Targeted '{target_svc}' because {', '.join(downstream)} depends on it "
                f"(single point of failure)."
            )
        else:
            reason = f"Targeted internal service '{target_svc}' for fault injection."

    action = _pick_heuristic_action(goal)
    inject_result = manipulate_container(target_svc, action, repo_name)
    actions_taken.append({"service": target_svc, "action": action, "result": inject_result})

    if inject_result.get("status") == "success":
        action_line = (
            f"Injected '{action}' on '{target_svc}' — container is now "
            f"{inject_result.get('new_status', 'updated')}."
        )
    else:
        action_line = f"Failed to run '{action}' on '{target_svc}': {inject_result.get('message')}"

    time.sleep(1.5)
    updated_containers = get_containers_status(repo_name)
    updated_statuses = _map_service_statuses(topo, updated_containers)
    status_summary = ", ".join(f"{svc}: {st}" for svc, st in updated_statuses.items())

    downstream_targets = dependents_of.get(target_svc, [])
    log_targets = downstream_targets if downstream_targets else [target_svc]
    log_findings: list[str] = []

    for svc in log_targets:
        log_res = get_container_logs(svc, repo_name, tail=20)
        if log_res.get("status") != "success":
            log_findings.append(f"- {svc}: could not read logs ({log_res.get('message')})")
            continue
        raw_logs = _strip_ansi(log_res.get("logs") or "").strip()
        error_lines = _extract_error_lines(raw_logs)
        if error_lines:
            log_findings.append(f"- {svc} errors detected: " + " | ".join(error_lines))
        else:
            log_findings.append(
                f"- {svc}: no errors in logs yet (send traffic to trigger downstream calls)."
            )

    recovery_hint = "Resume" if action == "pause" else "Restart"
    downstream_note = (
        f"Add request timeouts, circuit breakers, and fallback responses in {', '.join(downstream_targets)}."
        if downstream_targets
        else f"Verify healthchecks and restart policies for '{target_svc}'."
    )

    report.extend([
        f"Target & Reason: {reason}",
        f"Action: {action_line}",
        f"Stack Status: {status_summary}",
        "Log Check:\n" + "\n".join(log_findings),
        f"Next Step: {downstream_note} Select '{target_svc}' and click {recovery_hint} to restore it.",
    ])

    return {
        "log": "\n\n".join(report),
        "actions": actions_taken,
        "mode": "heuristic",
    }


def _post_gemini_with_fallback(api_key: str, primary_model: str, payload: dict) -> tuple[dict, str]:
    candidates = [primary_model] + [m for m in GEMINI_FALLBACK_MODELS if m != primary_model]
    last_error = None
    for model in candidates:
        url = GEMINI_GENERATE_URL.format(model=model)
        for attempt in range(2):
            try:
                resp = requests.post(url, params={"key": api_key}, json=payload, timeout=30)
            except requests.RequestException as e:
                last_error = f"Gemini request error ({model}): {e}"
                break
            if resp.ok:
                return resp.json(), model
            try:
                err_msg = resp.json().get("error", {}).get("message", resp.text)
            except Exception:
                err_msg = resp.text
            last_error = f"Gemini API error ({resp.status_code} on {model}): {err_msg}"
            if resp.status_code in (429, 503) and attempt == 0:
                time.sleep(1.5)
                continue
            if resp.status_code in (404, 429, 503):
                break
            raise RuntimeError(last_error)
    raise RuntimeError(last_error or "Gemini API request failed.")


def _run_gemini_chaos_agent(
    goal: str,
    repo_name: str,
    topology: dict,
    containers: list[dict],
    max_steps: int = 6,
) -> dict:
    api_key = _get_gemini_key()
    if not api_key:
        raise ValueError(
            "GEMINI_API_KEY is not configured. Set GEMINI_API_KEY (or GOOGLE_API_KEY) in your .env file."
        )

    active_model = GEMINI_MODEL or "gemini-3.5-flash-lite"
    system_prompt = _build_system_prompt(goal, topology, containers)
    gemini_tools = [{"functionDeclarations": GEMINI_TOOL_DECLARATIONS}]

    contents: list[dict] = [
        {
            "role": "user",
            "parts": [{"text": "Run a controlled chaos experiment on the active stack and report your findings."}],
        }
    ]

    step_summaries: list[str] = []
    narrative_parts: list[str] = []
    actions_taken: list[dict] = []

    for step in range(max_steps):
        payload: dict = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "tools": gemini_tools,
        }
        if step == max_steps - 1:
            payload["toolConfig"] = {"functionCallingConfig": {"mode": "NONE"}}

        data, used_model = _post_gemini_with_fallback(api_key, active_model, payload)
        if used_model != active_model:
            active_model = used_model

        candidates = data.get("candidates") or []
        if not candidates:
            break

        cand_content = candidates[0].get("content") or {}
        parts = cand_content.get("parts") or []

        text_chunks = [p["text"].strip() for p in parts if "text" in p and p["text"].strip()]
        if text_chunks:
            narrative_parts.append("\n".join(text_chunks))

        fn_calls = [p["functionCall"] for p in parts if "functionCall" in p]
        if not fn_calls:
            break

        # Preserve model content verbatim (including thoughtSignature) for multi-turn tool calls
        contents.append(cand_content)
        fn_responses = []
        for fc in fn_calls:
            fn_name = fc["name"]
            args = fc.get("args") or {}
            result = _execute_tool(fn_name, args, repo_name)
            if fn_name == "manipulate_container":
                actions_taken.append({
                    "service": args.get("service_name"),
                    "action": args.get("action"),
                    "result": result,
                })
            step_summaries.append(_format_tool_summary(fn_name, args, result))
            fn_responses.append({
                "functionResponse": {
                    "name": fn_name,
                    "response": result,
                }
            })

        contents.append({"role": "user", "parts": fn_responses})

    sections: list[str] = []
    if step_summaries:
        sections.append("Steps Executed:\n" + "\n".join(f"- {s}" for s in step_summaries))
    if narrative_parts:
        sections.append(narrative_parts[-1])

    return {
        "log": "\n\n".join(sections) or "Experiment completed.",
        "actions": actions_taken,
        "mode": "gemini",
    }


def run_chaos_agent_loop(
    goal: str,
    repo_name: str,
    topology: dict | None = None,
    mode: str = "auto",
    max_steps: int = 6,
) -> dict:
    """
    Autonomous SRE Chaos Agent supporting Google Gemini and a built-in
    heuristic mode (no API key required).
    """
    containers = get_containers_status(repo_name)
    if not containers:
        msg = "No containers found for this repository. Ensure Docker Desktop is running and the stack is up."
        return {"log": msg, "actions": [], "mode": mode}

    topo = topology or {}
    normalized_mode = (mode or "auto").lower()

    if normalized_mode == "heuristic":
        return _run_heuristic_chaos_agent(goal, repo_name, topo, containers)

    if normalized_mode == "gemini":
        try:
            return _run_gemini_chaos_agent(goal, repo_name, topo, containers, max_steps=max_steps)
        except Exception as e:
            return {
                "log": f"Gemini agent error: {str(e)}",
                "actions": [],
                "mode": "gemini",
            }

    if not _get_gemini_key():
        return _run_heuristic_chaos_agent(
            goal,
            repo_name,
            topo,
            containers,
            fallback_reason="No GEMINI_API_KEY configured — ran built-in heuristic mode.",
        )

    try:
        return _run_gemini_chaos_agent(goal, repo_name, topo, containers, max_steps=max_steps)
    except Exception as e:
        return _run_heuristic_chaos_agent(
            goal,
            repo_name,
            topo,
            containers,
            fallback_reason=f"Gemini unavailable ({e}) — ran built-in heuristic mode.",
        )
