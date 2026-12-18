import hashlib
import os
import tomllib
from pathlib import Path


def revision():
    digest = hashlib.sha256()
    for path in sorted([Path("config.toml"), *Path("app").glob("*.*"), *Path("data").glob("*.*")]):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


settings = tomllib.loads(Path("config.toml").read_text())
name = os.getenv("CONFIG", "baseline")
config = {k: v for k, v in settings.items() if not isinstance(v, dict)}
config.update(settings[name], name=name, version=revision())
