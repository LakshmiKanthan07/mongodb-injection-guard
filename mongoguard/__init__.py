"""mongoguard: block MongoDB operator injection by checking requests against endpoint schemas."""
from .canonical import canonical_value, canonicalise
from .inspect import check, violations

__all__ = ["canonical_value", "canonicalise", "check", "violations"]
__version__ = "0.1.0"
