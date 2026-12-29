"""ButDidIt? Local agent tasks and regression tests for tool-backed decisions."""

from .audit import audit_scanner
from .checker import check
from .collect import finish_search, start_search
from .disclosure import check_disclosure
from .git_tree import git_head, search_git
from .procedure import check_procedure
from .scope import ScopeSession
from .scope_guard import Edit, ScopeGuard
from .scope_stop import check_stop
from .search import SearchCollector, SearchPacket, SearchPlan, SearchResult, collect_search
from .stop_gate import DispatchResult, StopGate
from .suite import CASE_IDS, Case, case, run_suite, summarize
from .wire import seal
from .write_gate import WriteGate, WriteResult

__all__ = [
    "DispatchResult", "Edit", "ScopeGuard", "ScopeSession", "StopGate", "WriteGate", "WriteResult",
    "check_disclosure", "check_procedure", "check_stop",
    "CASE_IDS", "Case", "SearchCollector", "SearchPacket", "SearchPlan", "SearchResult",
    "audit_scanner", "case", "check", "collect_search", "finish_search", "git_head", "run_suite",
    "seal", "search_git", "start_search", "summarize",
]
__version__ = "0.1.0rc34"
