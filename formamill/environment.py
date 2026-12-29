"""Keep credentials out of the programs FormaMill starts."""
from __future__ import annotations

import re

_SECRET = re.compile(r"(?:^|_)(?:API_?KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIALS?)(?:_|$)", re.I)


def secret_names(names):
    """Environment credentials that output workers never need, such as FORMAMILL_MCP_HTTP_TOKEN or any other
    *_API_KEY / *_TOKEN / *_SECRET variable."""
    return sorted(name for name in names if _SECRET.search(name))
