"""Start the websites that tasks of OSWorld 2.1 use: a mail service, a calendar, a shop and twenty others, made by its
authors to stand for the real ones. Once, with Docker; they stay until they are stopped:

    uv run adapters/osworld2/websites.py            # the first time it builds them, which takes a while
    uv run adapters/osworld2/websites.py --gitlab   # with a GitLab, which two tasks need: 4 GB of memory more
    uv run adapters/osworld2/websites.py --stop

One set serves every episode, as each has a cookie of its own by which the sites keep it apart. They answer at
http://mailhub.localhost:8480 and so on, on this computer alone, and in the tasks' machine at the same address, as tide
leads the port there.

The authors put a Caddy before them that reads its rules from Docker, for which it needs all of Docker's rights on the
computer. The rules are fixed, so here an ordinary one gets them as a file. Their GitLab needs those rights, too, to
make its key and to run each job of an agent's pipeline in a container of its own. Here this script makes the key, and
the jobs run in the runner's container, an Alpine Linux, whatever image they name.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import secrets
import shutil
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import requests
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # as convert.py has it
from kit import CACHE

# As benchmark_releases/osworld-v2.1.json of the authors names it. Each site is a repository of its own within it.
URL, COMMIT = "https://github.com/Task-Web/OSWorld-web", "60c89fe6a8ed934668619d8d26132848239eb8ee"
PORT = 8480
SUFFIX = f"localhost:{PORT}"
PROJECT = "tide-osworld2"
CADDY = "caddy:2.8-alpine"
LEFT_OUT = {"basesite"}  # their pattern for a new one

# As https://github.com/Task-Web/gitlab has them at 8655d651722f. It answers at the same address here, in its own
# container and in the tasks' machine, and the pages that it publishes at http://NAME.pages.localhost:8480.
GITLAB = f"http://gitlab.{SUFFIX}"
GITLAB_KEY = CACHE / "osworld2/gitlab-key"  # grade.py reads it there
GITLAB_STARTS_S = 900
GITLAB_PARTS = {
    "services": {
        "gitlab": {
            "image": "gitlab/gitlab-ce:18.7.0-ce.0",
            "environment": {
                "GITLAB_OMNIBUS_CONFIG": f"external_url '{GITLAB}'\n"
                f"pages_external_url 'http://pages.{SUFFIX}'\n"
                "gitlab_pages['enable'] = true\n"
                "letsencrypt['enable'] = false\n"
                "prometheus_monitoring['enable'] = false\n"
                "puma['worker_processes'] = 2\n"
            },
            "extra_hosts": ["gitlab.localhost:127.0.0.1"],
            "networks": ["web"],
            "shm_size": "256m",
            "volumes": [
                "gitlab_config:/etc/gitlab",
                "gitlab_logs:/var/log/gitlab",
                "gitlab_data:/var/opt/gitlab",
            ],
        },
        "gitlab-runner": {
            "image": "gitlab/gitlab-runner:alpine-v18.7.0",
            "network_mode": "service:gitlab",  # so that the address leads there from here, too
            "volumes": ["gitlab_runner:/etc/gitlab-runner"],
        },
    },
    "volumes": dict.fromkeys(["gitlab_config", "gitlab_logs", "gitlab_data", "gitlab_runner"]),
    "networks": {"web": None},
}
GITLAB_RULES = (
    f"http://gitlab.localhost, http://*.pages.localhost {{\n\treverse_proxy gitlab:{PORT}\n}}\n"
)
# As GitLab's documentation makes one, for the first user, who may do everything. It has to have 20 characters.
MAKE_KEY = """
key = User.find_by_username('root').personal_access_tokens.create(
  scopes: ['api', 'sudo', 'admin_mode'], name: 'tide', expires_at: 365.days.from_now)
key.set_token('{key}')
key.save!
"""


def main() -> None:
    options = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    options.add_argument("--stop", action="store_true", help="stop them, and forget what they keep")
    options.add_argument("--gitlab", action="store_true", help="start a GitLab, too")
    options.add_argument("sites", nargs="*", help="only these, such as mailhub_web (default: all)")
    asked = options.parse_args()
    if shutil.which("docker") is None:
        sys.exit("The websites need Docker, with Docker Compose")
    folder = fetched()
    file = written(folder, asked.sites, gitlab=asked.gitlab or asked.stop)
    compose = ["docker", "compose", "-p", PROJECT, "-f", str(file)]
    if asked.stop:
        GITLAB_KEY.unlink(missing_ok=True)
        sys.exit(subprocess.run([*compose, "down", "--volumes"], check=False).returncode)
    # Not all at once, which would take every processor.
    few = {**os.environ, "HOST_SUFFIX": SUFFIX, "COMPOSE_PARALLEL_LIMIT": "3"}
    if code := subprocess.run([*compose, "up", "-d", "--build"], env=few, check=False).returncode:
        sys.exit(code)
    print(f"The websites answer at http://NAME.{SUFFIX}")
    if asked.gitlab:
        make_ready_gitlab(compose)
        print(f"GitLab answers at {GITLAB}")


def make_ready_gitlab(compose: list[str]) -> None:
    """Wait until GitLab answers, and give it what an episode needs: a key for the setup and the check, which make
    accounts and look into projects, and a runner for an agent's pipelines."""
    print("GitLab starts, which takes some minutes", flush=True)
    end = time.monotonic() + GITLAB_STARTS_S
    while _gitlab("GET", "/users/sign_in") is None:
        if time.monotonic() > end:
            sys.exit(f"GitLab does not answer. See: {' '.join(compose)} logs gitlab")
        time.sleep(5)
    if not (GITLAB_KEY.is_file() and _gitlab("GET", "/api/v4/user", GITLAB_KEY.read_text())):
        key = secrets.token_hex(10)
        run = [*compose, "exec", "-T", "gitlab", "gitlab-rails", "runner", "-"]
        subprocess.run(run, input=MAKE_KEY.replace("{key}", key), text=True, check=True)
        GITLAB_KEY.parent.mkdir(parents=True, exist_ok=True)
        GITLAB_KEY.unlink(missing_ok=True)
        with open(os.open(GITLAB_KEY, os.O_CREAT | os.O_WRONLY, 0o600), "w") as file:
            file.write(key)
    runner = [*compose, "exec", "-T", "gitlab-runner"]
    there = [*runner, "grep", "-qs", "executor", "/etc/gitlab-runner/config.toml"]
    if subprocess.run(there, check=False).returncode:
        any_job = {"runner_type": "instance_type", "run_untagged": "true"}
        made = _gitlab("POST", "/api/v4/user/runners", GITLAB_KEY.read_text(), any_job)
        if made is None:
            sys.exit("GitLab would not take a runner")
        register = ["gitlab-runner", "register", "--non-interactive", "--url", GITLAB]
        how = ["--token", made.json()["token"], "--executor", "shell", "--shell", "bash"]
        subprocess.run([*runner, *register, *how], check=True)


def _gitlab(way: str, path: str, key: str = "", form: dict | None = None):
    """GitLab's answer, or None when it has none or refuses."""
    headers = {"Host": f"gitlab.{SUFFIX}"} | ({"PRIVATE-TOKEN": key} if key else {})
    try:
        answer = requests.request(
            way, f"http://127.0.0.1:{PORT}{path}", headers=headers, data=form, timeout=30
        )
    except requests.RequestException:
        return None
    return answer if answer.ok else None


def fetched() -> Path:
    """The authors' files, downloaded at the first use."""
    there = CACHE / f"OSWorld-web-{COMMIT[:12]}"
    if there.exists():
        return there
    making = there.with_name(f"{there.name}.{os.getpid()}")
    making.mkdir(parents=True)
    git = ["git", "-C", str(making), "-c", "url.https://github.com/.insteadOf=git@github.com:"]
    try:
        for line in (
            ["init", "-q"],
            ["fetch", "-q", "--depth", "1", URL, COMMIT],
            ["checkout", "-q", "FETCH_HEAD"],
            ["submodule", "update", "-q", "--init", "--recursive", "--depth", "1", "--jobs", "4"],
        ):
            subprocess.run([*git, *line], check=True)
        making.rename(there)
    finally:
        shutil.rmtree(making, ignore_errors=True)
    return there


def written(folder: Path, only: list[str] | None = None, *, gitlab: bool = False) -> Path:
    """The file for Docker Compose that starts the sites in ``folder``, or ``only`` those, with one door for all."""
    files = [
        file
        for file in sorted(folder.glob("*/web-compose.yml"))
        if file.parent.name not in LEFT_OUT and (not only or file.parent.name in only)
    ]
    if only and (unknown := set(only) - {file.parent.name for file in files}):
        sys.exit(f"There is no website {', '.join(sorted(unknown))}")
    led = "".join(site for f in files for site in rules(f)) + (GITLAB_RULES if gitlab else "")
    caddyfile = "{\n\tauto_https off\n\tadmin off\n}\n" + led
    (folder / "Caddyfile.tide").write_text(caddyfile)
    door = {
        "image": CADDY,
        "ports": [f"127.0.0.1:{PORT}:80"],
        "networks": ["web"],
        "volumes": ["./Caddyfile.tide:/etc/caddy/Caddyfile:ro"],
        # Other rules make it another door, as this one reads them only when it starts.
        "labels": {"tide.rules": hashlib.sha256(caddyfile.encode()).hexdigest()[:16]},
    }
    # Each of the authors' files names the network, and Compose takes it only from files that stand side by side.
    named = {"services": {"door": door}, "networks": {"web": None}}
    (folder / "door.tide.yml").write_text(yaml.safe_dump(named))
    compose = folder / "docker-compose.tide.yml"
    parts = ["./door.tide.yml", *(f"./{file.relative_to(folder)}" for file in files)]
    if gitlab:
        (folder / "gitlab.tide.yml").write_text(yaml.safe_dump(GITLAB_PARTS))
        parts.append("./gitlab.tide.yml")
    compose.write_text(yaml.safe_dump({"include": parts}))
    return compose


def rules(file: Path) -> Iterator[str]:
    """What stands in a web-compose.yml for the authors' Caddy, in the words of a Caddyfile: a block for each address."""
    for service in yaml.safe_load(file.read_text())["services"].values():
        labels = service.get("labels") or {}
        if "caddy" not in labels:
            continue
        # "${CADDY_SCHEME-http://}studio.streamview.${HOST_SUFFIX:-localhost}", or several with a comma between.
        names = [
            one.rpartition("}")[0].partition("}")[2].partition("$")[0].strip(".")
            for one in labels["caddy"].split(",")
        ]
        ways = [f"\treverse_proxy {labels[name]}\n" for name in sorted(labels) if name != "caddy"]
        yield f"{', '.join(f'http://{name}.localhost' for name in names)} {{\n{''.join(ways)}}}\n"


if __name__ == "__main__":
    main()
