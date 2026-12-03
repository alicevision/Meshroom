#!/usr/bin/env python
# coding:utf-8

import os
import sys

import pytest

from meshroom.core.plugins.local import provided
from meshroom.core.plugins.local.provided import checkProvidedPackages, directRequirements, providedVersion
from ..utils import writeFile


def addDistribution(venv, name, version, requires=()):
    """ Add the metadata of an installed distribution to the fake virtual environment "venv". """
    lines = [f"Name: {name}", f"Version: {version}"] + [f"Requires-Dist: {r}" for r in requires]
    writeFile(venv / "lib" / "python3.11" / "site-packages" / f"{name}-{version}.dist-info" / "METADATA",
              "\n".join(lines) + "\n")


@pytest.fixture
def plugin(tmp_path, monkeypatch):
    """ A plugin folder with an empty virtual environment, AliceVision providing OpenImageIO 3.1.17. """
    venv = tmp_path / "venv"
    (venv / "lib" / "python3.11" / "site-packages").mkdir(parents=True)
    calls = []

    def fakeVersion(name, python, env):
        calls.append(name)
        return "3.1.17"

    monkeypatch.setattr(provided, "providedVersion", fakeVersion)
    return tmp_path, venv, calls


def test_directRequirements(tmp_path):
    writeFile(tmp_path / "requirements.txt",
              "# comment\n-r other.txt\n--index-url https://example.com\nnumpy<2  # inline\nOpenImageIO>=3.1\n")
    assert directRequirements(tmp_path) == ["numpy<2", "OpenImageIO>=3.1"]
    writeFile(tmp_path / "pyproject.toml", '[project]\nname = "p"\ndependencies = ["torch", "openimageio==3.1.*"]\n')
    assert directRequirements(tmp_path) == ["torch", "openimageio==3.1.*"]


def test_noProvidedRequirement(plugin):
    """ Without any requirement on a provided package, nothing is imported to check. """
    folder, venv, calls = plugin
    addDistribution(venv, "six", "1.17.0")
    assert checkProvidedPackages(folder, venv, None) == []
    assert calls == []


def test_compatibleRequirements(plugin):
    folder, venv, calls = plugin
    writeFile(folder / "requirements.txt", "OpenImageIO>=3.1\n")
    addDistribution(venv, "somedep", "1.0", ["openimageio==3.1.*", "six"])
    assert checkProvidedPackages(folder, venv, None) == []
    assert calls == ["OpenImageIO"]  # Imported once for all requirements


def test_incompatibleRequirements(plugin):
    """ The requesters and the versions are named, whether the plugin or a dependency asks. """
    folder, venv, _ = plugin
    writeFile(folder / "pyproject.toml", '[project]\nname = "p"\ndependencies = ["OpenImageIO<3.1.7"]\n')
    addDistribution(venv, "somedep", "1.0", ["OpenImageIO>=3.2"])
    problems = checkProvidedPackages(folder, venv, None)
    assert len(problems) == 2
    assert "the plugin requires 'OpenImageIO<3.1.7'" in problems[0]
    assert "somedep 1.0 requires 'OpenImageIO>=3.2'" in problems[1]
    assert all("AliceVision provides OpenImageIO 3.1.17" in p for p in problems)


def test_requirementsOfUnusedExtrasAreSkipped(plugin):
    folder, venv, _ = plugin
    addDistribution(venv, "somedep", "1.0", ['OpenImageIO>=9; extra == "images"'])
    assert checkProvidedPackages(folder, venv, None) == []


def test_installedProvidedPackage(plugin):
    """ A provided package installed in the plugin's environment is refused, with how to exclude it. """
    folder, venv, _ = plugin
    addDistribution(venv, "OpenImageIO", "3.1.6.0")
    problems = checkProvidedPackages(folder, venv, None)
    assert len(problems) == 1
    assert 'exclude-dependencies = ["OpenImageIO"]' in problems[0]


def test_providedVersion(tmp_path):
    """ The version is the one the plugin's interpreter imports, with the plugin's environment. """
    writeFile(tmp_path / "OpenImageIO" / "__init__.py", 'VERSION_STRING = "3.1.17"\n')
    env = dict(os.environ, PYTHONPATH=str(tmp_path))
    assert providedVersion("OpenImageIO", sys.executable, env) == "3.1.17"
    env = dict(os.environ, PYTHONPATH=str(tmp_path / "missing"))
    assert providedVersion("OpenImageIO", sys.executable, env) is None
