"""Deterministic identities for the framework's code and one run's environment settings."""

from __future__ import annotations

import hashlib as hashlib
import json as json
import os as os
import re
from importlib.metadata import packages_distributions, version
from pathlib import Path

from tide.entity.config import RunnerTimingConfig
from tide.entity.records import EPISODE_TRACE_SCHEMA
from tide.evaluation.run_options import RunOptions
from tide.interface.look import INTERACTABLES_PROTOCOL
from tide.tasks.adapters import TaskSource

# The installed tide package, a checkout's or site-packages': the harness hash names its files from
# the directory that holds it (tide/...), so a checkout and a wheel of the same sources hash alike.
_PACKAGE = Path(__file__).resolve().parents[1]


OUTPUT_CLOCK_POLICY = "finite_provider_native_usage_horizon_capped_or_unlimited_act_then_frame_v16"
# How a run that lets a turn list several actions runs a list (kernel/turns.py).
ACTION_LIST_POLICY = "in_order_checked_before_each_stopped_by_a_refusal_v1"
# How a run with a world tempo moves its world (sandbox/tempo.py).
TEMPO_POLICY = "paced_pause_advance_v1"

# Non-secret environment settings that change how the episode runs: the runner's timing; run_config
# adds the desktop's graphics and the variables that name the episode's images. What changes the
# agent's requests is the agent's to record, in its card (interface/agent_card.py settings).
_RUNTIME_ENV_KEYS = frozenset(variable for variable, _ in RunnerTimingConfig.ENVIRONMENT.values())


def tide_version() -> str:
    """The release of the distribution that installed tide."""
    return version(packages_distributions()["tide"][0])


# The framework package, top-level modules and all: its sources can change what a model sees, what
# it may emit, how actions execute, or how a run is recorded. Task/scorer content is covered by the
# suite fingerprint, each run's runtime settings by runtime_config_hash and its agent by its card,
# so neither configs/, task packages nor the agent belong here.
_SOURCE_SUFFIXES = frozenset({".py", ".yaml", ".yml", ".json", ".sh", ".toml"})
# The released harness version and its locked hash, a data file of the package outside the
# fingerprinted sources, like each suite manifest's version/suite_hash lock.
RELEASE_FILE = _PACKAGE / "harness_release.toml"
HARNESS_UNRELEASED = "+dev"


def _source_paths() -> list[Path]:
    return sorted(
        path
        for path in _PACKAGE.rglob("*")
        if path.is_file()
        and path.suffix in _SOURCE_SUFFIXES
        and "__pycache__" not in path.parts
        and path != RELEASE_FILE
    )


def _normalized_bytes(path: Path) -> bytes:
    data = path.read_bytes()
    try:
        return data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n").encode()
    except UnicodeDecodeError:
        return data


def runtime_dependencies() -> list[dict]:
    """Every installed distribution that the distribution which installed tide requires, directly
    or through another, with the extras each requirement names; not tide's own extras, nor a
    requirement whose marker this environment does not meet.

    Read from the environment rather than a lock file: an installed tide has no lock, and what is
    installed is what a run imports. Only name and version are identity: tide's own version, and
    how and from where the packages were installed, do not change model I/O.
    """
    from importlib.metadata import distribution, packages_distributions

    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name

    versions: dict[str, str] = {}
    followed: set[tuple[str, str]] = set()
    # Each distribution with one extra of it whose requirements to follow, "" for its own.
    pending = [(distribution(packages_distributions()["tide"][0]), "")]
    while pending:
        installed, extra = pending.pop()
        # requires is None for a distribution that requires nothing.
        for line in installed.requires or ():
            requirement = Requirement(line)
            if requirement.marker and not requirement.marker.evaluate({"extra": extra}):
                continue
            name = canonicalize_name(requirement.name)
            dependency = distribution(name)
            versions[name] = dependency.version
            for wanted in ("", *requirement.extras):
                if (name, wanted) not in followed:
                    followed.add((name, wanted))
                    pending.append((dependency, wanted))
    return [{"name": name, "version": version} for name, version in sorted(versions.items())]


def _entries_sha256(entries: list[tuple[bytes, bytes]]) -> str:
    """SHA-256 over (name, content) pairs, each part prefixed with its length."""
    digest = hashlib.sha256()
    for name, content in entries:
        for part in (name, content):
            digest.update(len(part).to_bytes(8, "big"))
            digest.update(part)
    return digest.hexdigest()


def harness_fingerprint() -> str:
    """Hash framework sources and installed runtime dependencies that can affect model I/O or
    actions."""
    entries = [
        (path.relative_to(_PACKAGE.parent).as_posix().encode(), _normalized_bytes(path))
        for path in _source_paths()
    ]
    entries.append(
        (
            b"<runtime-dependencies>",
            json.dumps(runtime_dependencies(), sort_keys=True, separators=(",", ":")).encode(),
        )
    )
    return _entries_sha256(entries)


def configuration_sha256(launch: dict) -> str:
    """Hash of the agent a Harbor trial runs: its card (interface/agent_card.py), as the trial
    worker's launch file holds it, not the command that launches it, whose paths are the
    machine's. Harbor's verify and aggregate and the upload compare it between resolution and the
    run and across runs."""
    return hashlib.sha256(
        json.dumps(launch["agent"]["card"], sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def harness_lock() -> tuple[str, str]:
    """Return the released (version, hash) the package's harness_release.toml locks."""
    import tomllib

    lock = tomllib.loads(RELEASE_FILE.read_text())
    version, locked = lock.get("version"), lock.get("hash")
    if not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+", version):
        raise ValueError(f"{RELEASE_FILE}: version must be a MAJOR.MINOR string")
    if not isinstance(locked, str) or not re.fullmatch(r"[0-9a-f]{64}", locked):
        raise ValueError(f"{RELEASE_FILE}: hash must be a SHA-256 hex digest")
    return version, locked


def harness_version(harness_hash: str | None = None) -> str:
    """Released harness version, or ``<version>+dev`` when the hash differs from the lock."""
    version, locked = harness_lock()
    current = harness_hash or harness_fingerprint()
    return version if current == locked else version + HARNESS_UNRELEASED


def run_config(options: RunOptions, source: TaskSource) -> dict:
    """The non-secret settings that materially change a run of the task ``source``: its run
    ``options``, how tide runs them, the environment variables that change it, the images it runs
    in and, where they do not say it, what its machine is made from (sandbox/machine.py identity).
    The agent's half, its model and how it builds its requests, is its card's
    (interface/agent_card.py settings), which the run records beside."""
    from tide.sandbox.apptainer import (
        GRAPHICS_ENV,
        RECORDING_ENV,
        SANDBOX,
        graphics_mode,
        recording_encoder,
        runtime_identity,
    )
    from tide.tasks.adapters import declared_images, sandbox_image_for
    from tide.tasks.catalog import task_adapter

    adapter = task_adapter(source)
    machine = adapter.machine()
    images = declared_images(adapter)
    # runtime_identity records SANDBOX itself always, a derived sandbox beside it.
    if (sandbox := sandbox_image_for(adapter)) is not SANDBOX:
        images = (sandbox, *images)
    # A prebuilt image's variable: the sandbox's and those of the images the task declares.
    keys = _RUNTIME_ENV_KEYS | {spec.env for spec in (SANDBOX, *images)}

    finite = options.token_budget is not None
    config = {
        "version": 48,
        "options": options.record(),
        "token_clock_output_accounting": (
            "provider_or_native_response_capped_at_remaining_episode_capacity_v2"
            if finite
            else "usage_audit_only_not_charged_v1"
        ),
        "token_clock_timing_policy": (
            None
            if options.clock == "wall"
            else "output_tokens_divided_by_tokens_per_frame"
            if finite
            else "fixed_action_at_observation_then_one_frame_per_decision"
        ),
        "output_clock_policy": OUTPUT_CLOCK_POLICY,
        "tempo_policy": TEMPO_POLICY,
        "action_list_policy": ACTION_LIST_POLICY,
        "realtime_business_action_barrier": "browser_input_to_server_and_render_completion_v2",
        "termination_snapshot_policy": "freeze_before_input_release_v2",
        "browser_raf_clock_policy": "persistent_60hz_grid_with_zero_time_action_commit_v3",
        "interactables_protocol": INTERACTABLES_PROTOCOL,
        "episode_trace_schema": EPISODE_TRACE_SCHEMA,
        "cdp_transport": "persistent_websocket_explicit_probe_preserves_default_target_v2",
        # A machine elsewhere uses no container of this computer, whether it could have one or not.
        "container_runtime": runtime_identity(images) if machine.serves_here else None,
        "environment_overrides": {
            **{k: v for k, v in sorted(os.environ.items()) if k in keys},
            GRAPHICS_ENV: graphics_mode(),
            RECORDING_ENV: recording_encoder(),
        },
    }
    if identity := machine.identity():
        config["machine"] = identity
    return config


def config_fingerprint(config: dict) -> str:
    payload = json.dumps(
        config,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()
    return hashlib.sha256(payload).hexdigest()
