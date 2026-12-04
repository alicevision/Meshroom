"""
Python packages provided by AliceVision, which plugins must use rather than install another copy of.

A second copy of such a package in a plugin's virtual environment loads a second copy of its native library
(e.g. libOpenImageIO) in the same process as AliceVision's, which breaks. So plugins exclude these packages
from their dependencies, even when a dependency of theirs requires them:
    - "pyproject.toml": "exclude-dependencies = ["OpenImageIO"]" in "[tool.uv]".
    - "requirements.txt": Meshroom passes them to "uv pip install --excludes".
The versions they request are still checked, after the installation, against the version AliceVision provides.
"""

from __future__ import annotations

import glob
import logging
import subprocess
import sys

from importlib import metadata as importlibMetadata
from pathlib import Path
from typing import Dict, List, Optional, Tuple

try:
    # "tomllib" is stdlib from Python 3.11 onward.
    import tomllib
except ImportError:
    import tomli as tomllib

from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version


# The packages AliceVision provides: their distribution name, and the module to import to get their version.
PROVIDED_PACKAGES: Dict[str, str] = {
    "OpenImageIO": "OpenImageIO",
}

_PROVIDED_NAMES = {canonicalize_name(name): name for name in PROVIDED_PACKAGES}


def venvSitePackages(venvFolder: Path) -> List[str]:
    """ Return the "site-packages" folders of the virtual environment "venvFolder". """
    return glob.glob(f"{venvFolder}/lib*/python[0-9].[0-9]*/site-packages") + \
           glob.glob(f"{venvFolder}/Lib/site-packages")


def venvPython(venvFolder: Path) -> Path:
    """ Return the Python interpreter of the virtual environment "venvFolder". """
    if sys.platform == "win32":
        return venvFolder / "Scripts" / "python.exe"
    return venvFolder / "bin" / "python"


def directRequirements(pluginFolder: Path) -> List[str]:
    """
    Return the requirements the plugin declares: the "[project].dependencies" of its "pyproject.toml" if it has one,
    otherwise the lines of its "requirements.txt" (without comments and pip options).
    """
    pyprojectFile = pluginFolder / "pyproject.toml"
    if pyprojectFile.is_file():
        with open(pyprojectFile, "rb") as tomlFile:
            return tomllib.load(tomlFile).get("project", {}).get("dependencies", [])
    requirementsFile = pluginFolder / "requirements.txt"
    if requirementsFile.is_file():
        lines = (line.split(" #", 1)[0].strip() for line in requirementsFile.read_text().splitlines())
        return [line for line in lines if line and not line.startswith(("#", "-"))]
    return []


def _providedRequirement(requirement: str) -> Optional[Requirement]:
    """ Return "requirement" parsed, if it is on a provided package and applies here, None otherwise. """
    try:
        parsed = Requirement(requirement)
    except InvalidRequirement:
        return None
    if canonicalize_name(parsed.name) not in _PROVIDED_NAMES:
        return None
    # shortcut: requirements of extras are skipped ("extra" is empty), even of extras that were installed.
    if parsed.marker is not None and not parsed.marker.evaluate({"extra": ""}):
        return None
    return parsed


def providedRequirements(pluginFolder: Path, venvFolder: Path) -> List[Tuple[str, Requirement]]:
    """
    Return the requirements on provided packages, with who requests them: the plugin itself, or any package
    installed in its virtual environment (their "Requires-Dist" metadata keeps them, even when excluded).
    """
    requirements = [("the plugin", r) for r in map(_providedRequirement, directRequirements(pluginFolder)) if r]
    for distribution in importlibMetadata.distributions(path=venvSitePackages(venvFolder)):
        requester = f"{distribution.metadata['Name']} {distribution.version}"
        requirements += [(requester, r) for r in map(_providedRequirement, distribution.requires or []) if r]
    return requirements


def installedProvidedPackages(venvFolder: Path) -> List[str]:
    """ Return the provided packages that are installed in the virtual environment "venvFolder". """
    names = (distribution.metadata["Name"]
             for distribution in importlibMetadata.distributions(path=venvSitePackages(venvFolder)))
    return [name for name in names if canonicalize_name(name) in _PROVIDED_NAMES]


def providedVersion(name: str, python: Path, env: Optional[dict]) -> Optional[str]:
    """
    Return the version of the provided package "name" that the plugin's processes import, by importing it with
    the plugin's interpreter and environment. Return None if it cannot be imported.
    """
    module = PROVIDED_PACKAGES[name]
    code = f"import {module} as m; print(getattr(m, '__version__', None) or m.VERSION_STRING)"
    result = subprocess.run([str(python), "-c", code], env=env, capture_output=True, text=True)
    if result.returncode != 0:
        logging.error(f"Cannot import '{module}' with '{python}':\n{result.stderr}")
        return None
    return result.stdout.strip()


def checkProvidedPackages(pluginFolder: Path, venvFolder: Path, env: Optional[dict]) -> List[str]:
    """
    Check that the plugin installed in "pluginFolder" (with its virtual environment "venvFolder") uses the packages
    AliceVision provides: none of them is installed in its environment, and the versions requested match.

    Args:
        pluginFolder: the folder of the plugin.
        venvFolder: its virtual environment.
        env: the environment of the plugin's processes, to import the provided packages as they do.

    Returns:
        list[str]: the problems found, empty if there is none.
    """
    problems = [f"'{name}' is provided by AliceVision and must not be installed in the plugin's environment: "
                f"exclude it from the plugin's dependencies (in its pyproject.toml, [tool.uv] "
                f"exclude-dependencies = [\"{name}\"])." for name in installedProvidedPackages(venvFolder)]
    if problems:
        return problems

    versions: Dict[str, Optional[str]] = {}
    for requester, requirement in providedRequirements(pluginFolder, venvFolder):
        name = _PROVIDED_NAMES[canonicalize_name(requirement.name)]
        if name not in versions:
            versions[name] = providedVersion(name, venvPython(venvFolder), env)
        version = versions[name]
        if version is None:
            problems.append(f"{requester} requires '{requirement}', but AliceVision does not provide '{name}'.")
            continue
        try:
            compatible = requirement.specifier.contains(Version(version), prereleases=True)
        except InvalidVersion:
            compatible = False
        if not compatible:
            problems.append(f"{requester} requires '{requirement}', but AliceVision provides {name} {version}.")
    return problems
