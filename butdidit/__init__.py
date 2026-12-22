"""ButDidIt? Local agent tasks and regression tests for tool-backed decisions."""

from .checker import check
from .suite import CASE_IDS, Case, case, run_suite, summarize
from .wire import seal

__all__ = ["CASE_IDS", "Case", "case", "check", "run_suite", "seal", "summarize"]
__version__ = "0.1.0rc10"
