import functools
import tomllib
from pathlib import Path


@functools.cache
def get_project_meta() -> dict:
    toml_path = Path() / 'pyproject.toml'

    with toml_path.open(mode='rb') as pyproject:
        return tomllib.load(pyproject)


def get_project_version() -> str:
    # Release tags are prefixed with `v` (e.g. `v1.3.0`), pyproject.toml holds the PEP 440 version
    return 'v' + get_project_meta()['project']['version']
