"""Local state is private to a checkout, even for the same PDK name."""
import hashlib
from pathlib import Path


def state(pdk):
    checkout = pdk.parent.parent.resolve()
    key = hashlib.sha256(str(checkout).encode()).hexdigest()[:12]
    return Path.home() / ".ted" / "openpdk" / key / pdk.name


def location(pdk, name):
    path = state(pdk) / name
    path.mkdir(parents=True, exist_ok=True)
    return path
