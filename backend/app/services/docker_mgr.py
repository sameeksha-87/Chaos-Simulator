import os
import re
import shutil
import subprocess
import threading

import docker

_client = None
_compose_lock = threading.Lock()


def get_client():
    """Create the Docker SDK client lazily so the backend can start
    even if Docker Desktop isn't fully ready yet."""
    global _client
    if _client is None:
        _client = docker.from_env(timeout=2)
    return _client


def get_docker_health() -> dict:
    """Check whether the Docker daemon is reachable."""
    global _client
    try:
        get_client().ping()
        return {"available": True, "error": None}
    except Exception as e:
        _client = None
        return {"available": False, "error": str(e)}


def get_docker_path() -> str:
    """Find docker.exe: PATH first, then common Windows install locations."""
    found = shutil.which("docker")
    if found:
        return found

    paths = [
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin\docker.exe"),
        r"C:\Program Files\Docker\Docker\resources\bin\docker.exe",
        r"C:\Program Files\DockerCli\docker.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Docker\Docker\resources\bin\docker.exe"),
    ]
    for p in paths:
        if os.path.exists(p):
            return p

    raise FileNotFoundError(
        "docker.exe not found. Install Docker Desktop or add it to PATH."
    )


def _normalize_project_name(name: str) -> str:
    """Docker Compose lowercases project names and strips chars outside [a-z0-9_-]."""
    return re.sub(r"[^a-z0-9_-]", "", name.lower())


def compose_project_name(repo_path: str) -> str:
    """Predictable compose project name derived from the repo folder name."""
    return _normalize_project_name(os.path.basename(os.path.normpath(repo_path)))


def _docker_env(docker_exe: str) -> dict:
    env = os.environ.copy()
    bin_dir = os.path.dirname(docker_exe)
    env["PATH"] = bin_dir + os.pathsep + env.get("PATH", "")
    return env


def _unpause_project_containers(project: str) -> None:
    """Unpause any paused containers for this project so `compose up` can start cleanly."""
    try:
        paused = get_client().containers.list(
            all=True,
            filters={"label": f"com.docker.compose.project={project}", "status": "paused"},
        )
        for c in paused:
            c.unpause()
    except Exception:
        pass


def run_docker_compose_up(repo_path: str, rebuild: bool = False) -> dict:
    if not _compose_lock.acquire(blocking=False):
        return {
            "status": "error",
            "output": "Another Docker Compose operation is already in progress. Please wait.",
        }
    try:
        docker_exe = get_docker_path()
        project = compose_project_name(repo_path)
        _unpause_project_containers(project)
        cmd = [docker_exe, "compose", "-p", project, "up", "-d"]
        if rebuild:
            cmd.append("--build")
        result = subprocess.run(
            cmd,
            cwd=repo_path,
            env=_docker_env(docker_exe),
            capture_output=True,
            text=True,
            check=True,
            timeout=300,
        )
        return {"status": "success", "output": result.stdout}
    except subprocess.TimeoutExpired:
        return {"status": "error", "output": "Docker Compose startup timed out after 5 minutes."}
    except subprocess.CalledProcessError as e:
        return {"status": "error", "output": e.stderr or str(e)}
    except Exception as e:
        return {"status": "error", "output": str(e)}
    finally:
        _compose_lock.release()


def run_docker_compose_down(repo_path: str) -> dict:
    try:
        docker_exe = get_docker_path()
        project = compose_project_name(repo_path)
        subprocess.run(
            [docker_exe, "compose", "-p", project, "down"],
            cwd=repo_path,
            env=_docker_env(docker_exe),
            capture_output=True,
            text=True,
            check=True,
        )
        return {"status": "success"}
    except subprocess.CalledProcessError as e:
        return {"status": "error", "output": e.stderr or str(e)}
    except Exception as e:
        return {"status": "error", "output": str(e)}


def get_containers_status(repo_name: str) -> list[dict]:
    try:
        project = _normalize_project_name(repo_name)
        containers = get_client().containers.list(
            all=True,
            filters={"label": f"com.docker.compose.project={project}"},
        )
        status_list = []
        for c in containers:
            labels = c.labels or {}
            status_list.append({
                "name": c.name,
                "service": labels.get("com.docker.compose.service", ""),
                "status": c.status,
                "health": c.attrs.get("State", {}).get("Health", {}).get("Status", "unknown"),
            })
        return status_list
    except Exception:
        return []


def _find_target_container(service_name: str, repo_name: str):
    """Find a container by compose project + service label, falling back to name substring."""
    project = _normalize_project_name(repo_name)
    client = get_client()

    containers = client.containers.list(
        all=True,
        filters={
            "label": [
                f"com.docker.compose.project={project}",
                f"com.docker.compose.service={service_name}",
            ]
        },
    )
    if containers:
        return containers[0]

    for c in client.containers.list(
        all=True,
        filters={"label": f"com.docker.compose.project={project}"},
    ):
        if service_name.lower() in c.name.lower():
            return c

    return None


_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[mK]")


def get_container_logs(service_name: str, repo_name: str, tail: int = 30) -> dict:
    try:
        target = _find_target_container(service_name, repo_name)
        if not target:
            return {"status": "error", "message": f"Container for service '{service_name}' not found."}
        raw_logs = target.logs(tail=tail).decode("utf-8", errors="replace")
        clean_logs = _ANSI_RE.sub("", raw_logs)
        return {"status": "success", "service": service_name, "logs": clean_logs}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def manipulate_container(service_name: str, action: str, repo_name: str) -> dict:
    try:
        target_container = _find_target_container(service_name, repo_name)
        if not target_container:
            return {"status": "error", "message": f"Container for service '{service_name}' not found."}

        if action == "pause":
            target_container.pause()
        elif action == "unpause":
            if target_container.status == "exited":
                target_container.start()
            else:
                target_container.unpause()
        elif action == "kill":
            target_container.stop()
        elif action == "restart":
            target_container.restart()
        else:
            return {"status": "error", "message": f"Invalid action specified: '{action}'."}

        target_container.reload()
        return {
            "status": "success",
            "service": service_name,
            "action_taken": action,
            "new_status": target_container.status,
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}
