"""ButDidIt? Local agent tasks and regression tests for tool-backed decisions."""

from .audit import audit_scanner
from .checker import check
from .collect import finish_search, start_search
from .git_tree import git_head, search_git
from .search import SearchCollector, SearchPacket, SearchPlan, SearchResult, collect_search
from .suite import CASE_IDS, Case, case, run_suite, summarize
from .wire import seal

__all__ = [
    "CASE_IDS", "Case", "SearchCollector", "SearchPacket", "SearchPlan", "SearchResult",
    "audit_scanner", "case", "check", "collect_search", "finish_search", "git_head", "run_suite",
    "seal", "search_git", "start_search", "summarize",
]
__version__ = "0.1.0rc19"
