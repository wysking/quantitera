# SPDX-License-Identifier: MIT
"""MIT compatibility shim forwarding to ``quantitera_calendars``.

This shim is MIT-licensed; the finite exchange calendar implementation and
source-derived schedule tables live in ``quantitera_calendars`` and are
excluded from the XERJ Corpus Hub reference subset. See ``licenses/README.md``
for provenance and boundary details.
"""

from quantitera_calendars import *  # noqa: F401,F403
