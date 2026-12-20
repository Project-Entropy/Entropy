"""Project Entropy package.

Public entry points (unchanged from the old flat modules):

    from entropy import Entropy, Key_Manager
"""

from .client import Entropy
from .key_manager import Key_Manager

__all__ = ["Entropy", "Key_Manager"]
