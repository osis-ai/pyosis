"""
pyosis

========
A library for A library for calling OSIS functions.
A library for extending OSIS functionality.
A library that allows users to use CAE with great flexibility.
"""

__version__ = "1.3.2"

from .core.engine import OSISEngine
from .core.batch import batch, flush, batch_state, BatchError
from .model import (
    Model,
    ModelSnapshot,
    diff_models,
    quantities,
    read_model,
    read_out,
    snapshot,
)
# from .core import engine
# from .ai.agents import BaseAgent
# from .core import osis_run

def get_version():
    return __version__
