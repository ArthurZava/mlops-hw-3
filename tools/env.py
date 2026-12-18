import json
import secrets
from pathlib import Path

state = json.loads(Path("data/service_state.json").read_text())
keys = ["DB_PASSWORD", "SERVICE_KEY"]
keys.extend("TOKEN_" + user["user_id"].upper() for user in state["identities"])
with Path(".env").open("x") as out:
    Path(".env").chmod(0o600)
    out.write(Path(".env.example").read_text())
    for key in keys:
        print(key, secrets.token_hex(24), sep="=", file=out)
