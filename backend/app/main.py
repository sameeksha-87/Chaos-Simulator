from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.models.schemas import (
    AgentRunRequest,
    ChaosInjectRequest,
    RepoAnalyzeRequest,
    WorkspaceLoadRequest,
)
from app.services.agent_core import run_chaos_agent_loop
from app.services.docker_mgr import (
    get_container_logs,
    get_containers_status,
    get_docker_health,
    manipulate_container,
    run_docker_compose_down,
    run_docker_compose_up,
)
from app.services.git_parser import (
    clone_and_parse_repo,
    list_workspace_repos,
    load_local_repo,
)

app = FastAPI(title="AI Chaos Simulator API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

active_state: dict = {
    "repo_name": None,
    "repo_path": None,
    "topology": {},
}


def _activate_and_spin_up(parsed: dict) -> dict:
    if "error" in parsed:
        raise HTTPException(status_code=400, detail=parsed["error"])

    docker_res = run_docker_compose_up(parsed["repo_path"])
    if docker_res["status"] == "error":
        raise HTTPException(status_code=500, detail=docker_res["output"])

    active_state["repo_name"] = parsed["repo_name"]
    active_state["repo_path"] = parsed["repo_path"]
    active_state["topology"] = parsed["topology"]

    return {
        "status": "success",
        "repo_name": parsed["repo_name"],
        "services": parsed["services"],
        "topology": parsed["topology"],
    }


@app.get("/api/workspaces")
def get_workspaces():
    return {"workspaces": list_workspace_repos()}


@app.post("/api/analyze-repo")
def analyze_repo(payload: RepoAnalyzeRequest):
    parsed = clone_and_parse_repo(payload.repo_url)
    return _activate_and_spin_up(parsed)


@app.post("/api/load-workspace")
def load_workspace(payload: WorkspaceLoadRequest):
    parsed = load_local_repo(payload.repo_name)
    return _activate_and_spin_up(parsed)


@app.get("/api/status")
def get_status():
    docker_health = get_docker_health()
    if not active_state["repo_name"]:
        return {
            "repo_name": None,
            "topology": {},
            "containers": [],
            "docker": docker_health,
        }

    containers = get_containers_status(active_state["repo_name"])
    return {
        "repo_name": active_state["repo_name"],
        "topology": active_state["topology"],
        "containers": containers,
        "docker": docker_health,
    }


@app.post("/api/inject-chaos")
def inject_chaos(payload: ChaosInjectRequest):
    if not active_state["repo_name"]:
        raise HTTPException(status_code=400, detail="No active repository stack running.")

    result = manipulate_container(
        payload.service_name,
        payload.action,
        active_state["repo_name"],
    )
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("message", "Chaos action failed."))
    return result


@app.get("/api/logs/{service_name}")
def read_service_logs(service_name: str, tail: int = 40):
    if not active_state["repo_name"]:
        raise HTTPException(status_code=400, detail="No active repository stack running.")

    result = get_container_logs(service_name, active_state["repo_name"], tail=tail)
    if result.get("status") == "error":
        raise HTTPException(status_code=404, detail=result.get("message", "Unable to fetch logs."))
    return result


@app.post("/api/run-chaos")
def run_chaos(payload: AgentRunRequest):
    if not active_state["repo_name"]:
        raise HTTPException(status_code=400, detail="No active repository stack running.")

    result = run_chaos_agent_loop(
        payload.goal or "Find architectural bottlenecks and cascading failure points.",
        active_state["repo_name"],
        topology=active_state["topology"],
        mode=payload.mode or "auto",
    )
    return {
        "status": "success",
        "mode": result.get("mode", payload.mode or "auto"),
        "log": result["log"],
        "actions": result["actions"],
    }


@app.post("/api/teardown")
def teardown():
    if active_state["repo_path"]:
        res = run_docker_compose_down(active_state["repo_path"])
        if res.get("status") == "error":
            raise HTTPException(status_code=500, detail=res.get("output", "Teardown failed."))

    active_state["repo_name"] = None
    active_state["repo_path"] = None
    active_state["topology"] = {}
    return {"status": "success"}
