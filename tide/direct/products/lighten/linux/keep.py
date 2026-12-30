"""Put the key or sign-in that configure.py wrote into the desktop's keyring, where alone Lighten reads it
on Linux, under the names it has there."""

import json
import os
from pathlib import Path

import secretstorage

NAMES = {"chatgpt-sign-in": "ChatGPT sign-in"}

written = Path(os.environ["LIGHTEN_HOME"], "secrets.json")
keyring = secretstorage.get_default_collection(secretstorage.dbus_init())
for name, secret in json.loads(written.read_text()).items():
    name = NAMES.get(name, name)
    entry = {"service": "Lighten", "username": name, "target": "default"}
    keyring.create_item(f"Lighten: {name}", entry, secret.encode(), replace=True)
written.unlink()
