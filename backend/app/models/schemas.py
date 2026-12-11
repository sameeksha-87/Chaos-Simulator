from pydantic import BaseModel
from typing import Optional


class RepoAnalyzeRequest(BaseModel):
    repo_url: str


class WorkspaceLoadRequest(BaseModel):
    repo_name: str


class ChaosInjectRequest(BaseModel):
    service_name: str
    action: str  # "pause", "unpause", "kill", "restart"


class AgentRunRequest(BaseModel):
    goal: Optional[str] = "Find architectural bottlenecks and cascading failure points."
    mode: Optional[str] = "auto"  # "auto", "gemini", "heuristic"
