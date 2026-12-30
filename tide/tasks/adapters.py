"""Task adapters: how tide runs one kind of task, registered under a short name.

A task names its adapter in [metadata.tide] adapter. An installed package registers its adapter
class as a Python entry point in the ADAPTER_GROUP group ("name = module:Class"); tide loads an
adapter when a task first names it and makes one instance of it, without arguments.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import cache
from importlib.metadata import EntryPoint, entry_points
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

from tide.sandbox.apptainer import SANDBOX, ImageSpec
from tide.tasks.contract import Capabilities, Task
from tide.tasks.task_format import TideTaskConfig

if TYPE_CHECKING:
    from tide.sandbox.machine import Machine

# The entry point group a package of tasks registers under.
ADAPTER_GROUP = "tide.task_adapters"


@dataclass(frozen=True)
class TaskSource:
    """One task package, as tide read it."""

    task_id: str  # the package directory's name, as Harbor names a task
    directory: Path
    tide: TideTaskConfig  # [metadata.tide], checked
    metadata: Mapping[str, Any]  # the rest of [metadata], for the adapter to check
    adapter: TaskAdapter | None = None  # its own; None: the registered one that ``tide`` names


class TaskAdapter:
    """Builds the tasks of one kind. Its ``capabilities`` hold for every task it builds, and a
    task's [metadata.tide] category must be one of its ``categories``."""

    capabilities: ClassVar[Capabilities] = Capabilities()
    categories: ClassVar[frozenset[str]] = frozenset()

    def load_task(self, source: TaskSource) -> Task:
        raise NotImplementedError

    def execution_sources(self) -> tuple[Path, ...]:
        """The files and directories besides the task packages whose content decides how the
        adapter's tasks run and are scored; a suite's hash covers them (suites.py)."""
        return ()

    def ports(self) -> tuple[int, ...]:
        """The base ports its tasks' services use besides those a task's [metadata.tide.
        browser_game] names; each lane adds its offset (sandbox/lane.py isolated_task_port).
        Every declared port is checked against the others when the tasks are read (catalog.py)."""
        return ()

    def images(self) -> tuple[ImageSpec, ...]:
        """The Apptainer images its tasks run in besides the sandbox, such as a task server's;
        tide builds them with the sandbox (tide setup) and checks them before a trial."""
        return ()

    def sandbox_image(self) -> ImageSpec | None:
        """The sandbox its tasks run in when it is not SANDBOX: an image derived from SANDBOX
        (ImageSpec.base) that adds what they need, such as a desktop application. None: SANDBOX.
        tide builds it with the sandbox (tide setup) and checks it before a trial."""
        return None

    def machine(self) -> Machine:
        """The machine its tasks run on, not started: the Linux sandbox of their image. An adapter
        whose tasks run on another operating system returns that system's class
        (sandbox/machine.py)."""
        from tide.sandbox.linux_machine import LinuxMachine

        return LinuxMachine(sandbox_image_for(self))


@cache
def registered_adapters() -> dict[str, EntryPoint]:
    """The adapters the installed packages register, by name."""
    return unique_entry_points(entry_points(group=ADAPTER_GROUP), "task adapter")


@cache
def adapter(name: str) -> TaskAdapter:
    """The one instance of the adapter registered as ``name``."""
    return registered_adapters()[name].load()()


@cache
def registered_images() -> tuple[ImageSpec, ...]:
    """The images the registered adapters declare besides the sandbox: those their tasks run in
    beside it (images) and those they derive from it (sandbox_image)."""
    images: dict[str, ImageSpec] = {}
    for name in sorted(registered_adapters()):
        task_adapter = adapter(name)
        derived = task_adapter.sandbox_image()
        for spec in (*task_adapter.images(), *(() if derived is None else (derived,))):
            # Its name is its file's (sandbox/apptainer.py image_path).
            if spec.name == SANDBOX.name or spec.name in images:
                raise RuntimeError(f"Adapter {name!r} names an image {spec.name!r} already named")
            images[spec.name] = spec
    return tuple(images.values())


def declared_images(task_adapter: TaskAdapter) -> tuple[ImageSpec, ...]:
    """The images ``task_adapter`` declares, through registered_images's check that no two images
    share a name: what a run of its task uses besides the sandbox. A task folder's own (folder_task.py)
    is no registered one."""
    declared, registered = task_adapter.images(), registered_images()
    own = (spec for spec in declared if spec not in registered)
    return (*(spec for spec in registered if spec in declared), *own)


def sandbox_image_for(task_adapter: TaskAdapter) -> ImageSpec:
    """The sandbox ``task_adapter``'s tasks run in: the image it derives (sandbox_image), after
    registered_images's check that no two images share a name, else SANDBOX."""
    registered_images()
    return task_adapter.sandbox_image() or SANDBOX


def unique_entry_points(entries: Iterable[EntryPoint], kind: str) -> dict[str, EntryPoint]:
    """Entry points by name; two packages may not register one name."""
    found: dict[str, EntryPoint] = {}
    for entry in entries:
        if entry.name in found:
            raise RuntimeError(
                f"Two packages register the {kind} {entry.name!r}: "
                f"{found[entry.name].value} and {entry.value}"
            )
        found[entry.name] = entry
    return found
