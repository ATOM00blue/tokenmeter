"""tokenmeter — estimate LLM token counts and dollar cost for text, files, and directories.

Public library API
------------------
>>> from tokenmeter import count, cost, estimate, list_models, get_model
>>> count("hello world", model="gpt-4o")
2
>>> cb = cost("hello world", model="gpt-4o", output_tokens=50)
>>> round(cb.total_cost, 6)
0.000505
>>> est = estimate("bonjour le monde", model="claude-opus-4-7")
>>> est.is_estimate
True

See https://github.com/ATOM00blue/tokenmeter for full docs.
"""

from __future__ import annotations

from .core import (
    CostBreakdown,
    Estimate,
    FileResult,
    ScanResult,
    cost,
    count,
    estimate,
    expand_glob,
    iter_files,
    scan,
)
from .models import (
    ModelInfo,
    UnknownModelError,
    get_model,
    is_known,
    list_models,
    list_providers,
)
from .tokenizer import TokenCount, count_tokens

__version__ = "0.1.0"

__all__ = [
    "__version__",
    # primary API
    "count",
    "cost",
    "estimate",
    # registry
    "get_model",
    "list_models",
    "list_providers",
    "is_known",
    "ModelInfo",
    "UnknownModelError",
    # lower-level / advanced
    "count_tokens",
    "TokenCount",
    "scan",
    "iter_files",
    "expand_glob",
    "CostBreakdown",
    "Estimate",
    "FileResult",
    "ScanResult",
]
