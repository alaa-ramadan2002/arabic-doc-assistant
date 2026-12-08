"""Arabic Doc Assistant: ask a question about an Arabic PDF, get cited answers."""

from .answer import Answer, Citation
from .pipeline import Assistant, DocumentInfo

__all__ = ["Answer", "Assistant", "Citation", "DocumentInfo"]
__version__ = "1.0.0"
