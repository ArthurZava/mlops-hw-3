import json
import os
from pathlib import Path

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer


identities = json.loads(Path("data/service_state.json").read_text())["identities"]
tokens = {os.environ["TOKEN_" + row["user_id"].upper()]: row["user_id"] for row in identities}


def current_user(auth: HTTPAuthorizationCredentials = Depends(HTTPBearer())) -> str:
    if auth.credentials not in tokens:
        raise HTTPException(401, "Неизвестный токен")
    return tokens[auth.credentials]
