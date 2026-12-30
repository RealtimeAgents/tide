"""Write Lighten's configuration and its key or sign-in: what a person does in its setup.

What is not said here has the application's own default."""

import base64
import json
import os
from pathlib import Path

# On Linux it is another folder, which start.sh there names.
HOME = Path(os.environ.get("LIGHTEN_HOME", "~/Library/Application Support/Lighten")).expanduser()


def sign_in() -> str:
    """The Codex CLI's ChatGPT sign-in, in the form Lighten keeps one of its own."""
    tokens = json.loads(Path("~/.codex/auth.json").expanduser().read_text())["tokens"]
    claims = tokens["access_token"].split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(claims + "=" * (-len(claims) % 4)))
    kept = {name: tokens[name] for name in ("access_token", "id_token", "account_id")}
    return json.dumps({**kept, "expires_at": claims["exp"]})


# The entry the application's setup writes for a model of the account, and what goes with it.
account = os.environ["TIDE_ACCOUNT"]
model = {
    "name": "main",
    "model": os.environ["TIDE_MODEL"],
    "effort": "none",
    "limits": {"first_ms": 20000, "idle_ms": 20000, "total_ms": 60000},
}
if account == "codex":
    model |= {"provider": "chatgpt", "base_url": "https://chatgpt.com/backend-api/codex"}
    secrets = {"chatgpt-sign-in": sign_in()}
elif account == "openrouter":
    model |= {
        "provider": "openai_chat",
        "base_url": "https://openrouter.ai/api/v1",
        "api_key_env": "OPENROUTER_API_KEY",
        "extra": {"usage": {"include": True}},
    }
    secrets = {"OPENROUTER_API_KEY": os.environ["OPENROUTER_API_KEY"]}
else:  # a server of the user's own
    model |= {
        "provider": "openai_chat",
        "base_url": os.environ["TIDE_MODEL_URL"],
        # As its setup leaves it there: what it knows of the model's family holds, and not every server
        # takes the word "none".
        "effort": None,
        # Those its setup gives a server nearby, which may load the model when it is first asked.
        "limits": {"first_ms": 180000, "idle_ms": 60000, "total_ms": 600000},
    }
    secrets = {}
    if key := os.environ.get("OPENAI_API_KEY"):
        model["api_key_env"] = "OPENAI_API_KEY"
        secrets = {"OPENAI_API_KEY": key}

# Without this it downloads a speech model when it starts, though nobody speaks to it.
voice = {"engine": "off"}
if os.environ["TIDE_INPUT"] == "speech":
    # One of the models its setup lists for Chinese and English; install.sh has fetched it. The guest
    # has no graphics processor that a recogniser can use: the model the setup recommends takes some
    # ten seconds for a sentence there, and the one it calls faster mishears most Chinese ones.
    voice = {
        "engine": "local",
        "languages": ["zh", "en"],
        "local": {"model": "Qwen3-ASR-0.6B"},
    }

# Its usual team, one model that does everything, with the name of that model.
team = {"class": "single", "version": 1, "params": {"fast": "main"}}
config = {
    "models": [model],
    "session": {
        "team": "one",
        "budget_usd": 1.0,
        # Nobody can answer: a task that comes to one of its limits ends, in place of waiting.
        "attended": False,
        # By itself it asks after 36 looks whether to go on, and with nobody there it stops: in a game that
        # is over before the game is. The task has its own time.
        "limits": {"ordinary": {"rounds": 0}},
        # Nothing is remembered of earlier tasks.
        "memory": {"on": False},
    },
    # Its questions before an action, such as sending, count as answered with yes.
    "gate": {"pre_authorized": True},
    "voice": voice,
    # The command `lighten`, which gives it the task, reaches it only with this switch on.
    "mcp": True,
    # In a file: macOS asks for a password when an application reads a key that another program put
    # into the keychain.
    "secrets": "file",
    "records_dir": "/logs/agent/lighten",
}

os.umask(0o077)
(HOME / "config/teams").mkdir(parents=True)
(HOME / "config/teams/one.json").write_text(json.dumps(team, indent=2))
(HOME / "config/config.json").write_text(json.dumps(config, indent=2))
(HOME / "secrets.json").write_text(json.dumps(secrets))
