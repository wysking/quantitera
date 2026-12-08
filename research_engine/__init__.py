# SPDX-License-Identifier: MIT
"""QuantItera public research engine package.

Provides an append-only judgement ledger, point-in-time evidence and prior
expectation boundaries, asset-scoped knowledge supersession, automated maturity
reviews, optional private provider hooks (always ``execution_allowed=False``),
and separate research and live portfolio TWR scorecards. Exchange calendars are
packaged separately in ``quantitera_calendars``.
"""

__version__ = "0.5.0"
__all__ = ["__version__"]
