import sys

import mock
import pytest

import batou
from batou.component import Component
from batou.lib.python import Package, VirtualEnv
from batou.utils import CmdExecutionError


def venv_with_package(root, version):
    """Build a VirtualEnv hierarchy with one managed package."""
    venv = VirtualEnv(version)
    root.component += venv
    pkg = Package("foo", version="1.0")
    venv += pkg
    return venv, pkg


@pytest.mark.skipif(
    sys.version_info >= (3, 7),
    reason="python 2.7 only available in tests with python 3.6",
)
def test_venv_updates_if_python_changes(root):
    import ast

    class Playground(Component):
        namevar = "version"

        def configure(self):
            self.venv = VirtualEnv(self.version)
            self += self.venv

    playground = Playground("2.7")
    root.component += playground
    playground.deploy()
    root.component.sub_components.remove(playground)

    playground = Playground("3")
    root.component += playground
    playground.deploy()

    out, err = playground.cmd(
        '{}/bin/python -c "import sys; print(sys.version_info[:2])"'.format(
            playground.workdir
        )
    )
    assert 3 == ast.literal_eval(out)[0]


@pytest.mark.skipif(
    sys.version_info >= (3, 7),
    reason="python 2.7 only available in tests with python 3.6",
)
def test_venv_does_not_update_if_python_does_not_change(root):
    class Playground(Component):
        namevar = "version"

        def configure(self):
            self.venv = VirtualEnv(self.version)
            self += self.venv

    playground = Playground("2.7")
    root.component += playground
    playground.deploy()
    assert playground.changed
    playground.deploy()
    assert not playground.changed


def test_py27_venv_verifies_pkg_with_pkg_resources(root):
    # importlib.metadata (used on modern pythons) requires Python >= 3.8:
    # on py2.7 venvs it always failed and re-installed every package on
    # every deploy. The py2.7 implementation must fall back to
    # pkg_resources.
    venv, pkg = venv_with_package(root, "2.7")
    venv.venv.cmd = mock.Mock()

    venv.venv.verify_pkg(pkg)

    assert venv.venv.cmd.call_count == 1
    command = venv.venv.cmd.mock_calls[0][1][0]
    assert "import pkg_resources" in command
    assert "pkg_resources.require('foo')" in command
    assert "pkg_resources.parse_version('1.0')" in command
    assert "importlib.metadata" not in command


def test_py27_venv_updates_pkg_if_pkg_resources_check_fails(root):
    venv, pkg = venv_with_package(root, "2.7")
    venv.venv.cmd = mock.Mock(
        side_effect=CmdExecutionError("bin/python -c ...", 1, "", "")
    )

    with pytest.raises(batou.UpdateNeeded):
        venv.venv.verify_pkg(pkg)


def test_package_verify_delegates_to_py27_venv_override(root):
    # The real call path: Package.verify() delegates to the venv
    # implementation of its parent VirtualEnv.
    venv, pkg = venv_with_package(root, "2.7")
    venv.venv.cmd = mock.Mock(
        side_effect=CmdExecutionError("bin/python -c ...", 1, "", "")
    )

    with pytest.raises(batou.UpdateNeeded):
        pkg.verify()


def test_modern_venv_verifies_pkg_with_importlib_metadata(root):
    # Guard the other side of the split: modern pythons keep using
    # importlib.metadata.
    venv, pkg = venv_with_package(root, "3.13")
    venv.venv.cmd = mock.Mock()

    venv.venv.verify_pkg(pkg)

    command = venv.venv.cmd.mock_calls[0][1][0]
    assert "import importlib.metadata" in command
    assert "pkg_resources" not in command
