"""
evaluation/baselines/ — the comparison systems of plan 13.22 (B1 bm25_only, B2 agent_tools). B3 is the existing system (agentic_rag.py) and is
not touched. These classes only import from rag/; nothing in rag/ imports them.

This file only names the systems and the folder each one's runs go to; it imports nothing heavy, so run_system.py, batch.py and the dashboard
export can use it without loading the retrieval code.
"""

FULL = "full"                                   # B3, the existing system; the value a missing `system` field means
BASELINES = ("bm25_only", "agent_tools")        # B1, B2
SYSTEMS = (FULL,) + BASELINES


def check_system(system: str) -> str:
    if system not in SYSTEMS:
        raise ValueError(f"unknown system {system!r}; expected one of {', '.join(SYSTEMS)}")
    return system


def runs_name(system: str = FULL) -> str:
    """Folder (inside a question's folder) that holds this system's runs: `runs` for the full system, `runs_<system>` for the others."""
    return "runs" if check_system(system) == FULL else f"runs_{system}"


def system_of_dir(case_dir: str) -> str:
    """Which system a case's `dir` ('runs/run03', 'runs_bm25_only/run01') belongs to; anything else (tests/pipeline_setup/...) is not a run."""
    head = case_dir.replace("\\", "/").split("/", 1)[0]
    if head == "runs":
        return FULL
    for s in BASELINES:
        if head == runs_name(s):
            return s
    return ""
