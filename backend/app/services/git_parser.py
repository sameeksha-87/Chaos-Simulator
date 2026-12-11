import os
import re
import git
import yaml
from app.config import WORKSPACE_DIR


def _normalize_depends_on(raw_depends) -> list[str]:
    """Normalize Docker Compose depends_on (list or dict) to a list of service names."""
    if isinstance(raw_depends, list):
        return [str(dep) for dep in raw_depends]
    if isinstance(raw_depends, dict):
        return [str(dep) for dep in raw_depends.keys()]
    return []


def _parse_compose_topology(repo_path: str) -> dict:
    """Locate and parse docker-compose.yml/yaml into a service topology dict."""
    compose_file = None
    for filename in ["docker-compose.yml", "docker-compose.yaml"]:
        candidate = os.path.join(repo_path, filename)
        if os.path.exists(candidate):
            compose_file = candidate
            break

    if not compose_file:
        raise FileNotFoundError("No docker-compose.yml or docker-compose.yaml found in the repository root.")

    with open(compose_file, "r", encoding="utf-8") as f:
        compose_data = yaml.safe_load(f) or {}

    raw_services = compose_data.get("services") or {}
    if not isinstance(raw_services, dict) or not raw_services:
        raise ValueError("No services defined in docker-compose file.")

    topology = {}
    for service_name, service_cfg in raw_services.items():
        cfg = service_cfg if isinstance(service_cfg, dict) else {}
        ports = cfg.get("ports") or []
        topology[service_name] = {
            "depends_on": _normalize_depends_on(cfg.get("depends_on")),
            "ports": [str(p) for p in ports] if isinstance(ports, list) else [],
            "image": cfg.get("image"),
        }

    return topology


def _sanitize_repo_name(raw_name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]", "", raw_name.strip())
    if not cleaned or cleaned in {".", ".."}:
        raise ValueError("Invalid repository name.")
    return cleaned


def clone_and_parse_repo(repo_url: str) -> dict:
    try:
        url = repo_url.strip()
        if not url:
            return {"error": "Repository URL cannot be empty."}

        os.makedirs(WORKSPACE_DIR, exist_ok=True)
        raw_name = url.rstrip("/").split("/")[-1].replace(".git", "")
        repo_name = _sanitize_repo_name(raw_name)
        repo_path = os.path.join(WORKSPACE_DIR, repo_name)

        if not os.path.exists(repo_path):
            git.Repo.clone_from(url, repo_path)

        topology = _parse_compose_topology(repo_path)
        return {
            "repo_name": repo_name,
            "repo_path": repo_path,
            "services": list(topology.keys()),
            "topology": topology,
        }
    except Exception as e:
        return {"error": str(e)}


def load_local_repo(repo_name: str) -> dict:
    try:
        safe_name = _sanitize_repo_name(repo_name)
        repo_path = os.path.join(WORKSPACE_DIR, safe_name)
        if not os.path.isdir(repo_path):
            return {"error": f"Workspace '{safe_name}' not found."}

        topology = _parse_compose_topology(repo_path)
        return {
            "repo_name": safe_name,
            "repo_path": repo_path,
            "services": list(topology.keys()),
            "topology": topology,
        }
    except Exception as e:
        return {"error": str(e)}


def list_workspace_repos() -> list[str]:
    """List workspace subdirectories that contain a docker-compose file."""
    if not os.path.isdir(WORKSPACE_DIR):
        return []
    repos = []
    for entry in sorted(os.listdir(WORKSPACE_DIR)):
        full_path = os.path.join(WORKSPACE_DIR, entry)
        if not os.path.isdir(full_path):
            continue
        if any(
            os.path.exists(os.path.join(full_path, name))
            for name in ("docker-compose.yml", "docker-compose.yaml")
        ):
            repos.append(entry)
    return repos
