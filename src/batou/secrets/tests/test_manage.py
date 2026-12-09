import glob
import os
import shutil
import sys
import textwrap

import pytest

from batou.environment import UnknownEnvironmentError

from ..encryption import GPGEncryptedFile
from ..manage import (
    add_user,
    decrypt_to_stdout,
    reencrypt,
    remove_user,
    summary,
)
from .test_secrets import cleartext_file, encrypted_file


@pytest.mark.parametrize("func", (add_user, remove_user))
def test_manage__1(monkeypatch, func):
    """It raises an exception if called with an unknown environment."""
    monkeypatch.chdir("examples/errors")
    with pytest.raises(UnknownEnvironmentError) as err:
        func("max@example.com", "foo,bar,errors")
    assert "Unknown environment(s): foo, bar" == str(err.value)


def test_manage__2(tmp_path, monkeypatch, capsys):
    """It allows to add/remove users."""
    shutil.copytree("examples/errors", tmp_path / "errors", symlinks=True)
    monkeypatch.chdir(tmp_path / "errors")

    summary()
    out, err = capsys.readouterr()
    assert "41F5816A" in out

    remove_user("41F5816A", "errors")
    summary()
    out, err = capsys.readouterr()
    assert "41F5816A" not in out

    add_user("41F5816A", "errors")
    summary()
    out, err = capsys.readouterr()
    assert "41F5816A" in out


@pytest.mark.skipif(
    sys.version_info < (3, 7),
    reason="age is available in tests with python 3.7 only",
)
def test_manage__2_age(tmp_path, monkeypatch, capsys):
    """It allows to add/remove_users in an age encrypted environment."""
    shutil.copytree(
        "examples/tutorial-secrets",
        tmp_path / "tutorial-secrets",
        symlinks=True,
    )
    monkeypatch.chdir(tmp_path / "tutorial-secrets")

    key_name = "https://github.com/ctheune.keys"

    summary()
    out, err = capsys.readouterr()
    assert key_name in out

    remove_user(key_name, "age,age-diffable")
    summary()
    out, err = capsys.readouterr()
    assert key_name not in out

    add_user(key_name, "age,age-diffable")
    summary()
    out, err = capsys.readouterr()
    assert key_name in out


def test_manage__summary__1(capsys, monkeypatch):
    """It prints a summary of the environments, members and secret files."""
    monkeypatch.chdir("examples/errors")
    assert summary() == 0  # exit code
    out, err = capsys.readouterr()
    expected = textwrap.dedent(
        """\
        errors
        \t members
        \t\t- 8D58FCFB
        \t\t- 41F5816A
        \t secret files
        \t\t(none)

    """
    )
    assert out == expected
    assert err == ""


@pytest.mark.skip
def test_manage__summary__2(capsys, monkeypatch):
    """It prints an error message on decoding problems."""
    monkeypatch.chdir("examples/errors")
    monkeypatch.setitem(os.environ, "GNUPGHOME", "")
    assert summary() == 1  # exit code
    out, err = capsys.readouterr()
    expected = "Exitcode 2 while calling: gpg --decrypt"
    assert out == "errors\n"
    assert err.startswith(expected)


def test_manage__summary__3(capsys, monkeypatch):
    """It can decode files where the host is not present."""
    monkeypatch.chdir("examples/errors2")
    assert summary() == 0  # exit code
    out, err = capsys.readouterr()
    expected = "secretserror\n\t members"
    assert expected in out
    assert err == ""


@pytest.mark.skipif(
    sys.version_info < (3, 7),
    reason="age is not available with python<3.7.",
)
def test_manage__reencrypt__1(tmp_path, monkeypatch):
    """It re-encrypts all files with the current members."""
    shutil.copytree(
        "examples/tutorial-secrets",
        tmp_path / "tutorial-secrets",
        symlinks=True,
    )

    monkeypatch.chdir(tmp_path / "tutorial-secrets")

    # Delete age_keys.txt files to force key change detection
    # This simulates the scenario where keys have changed
    for path in glob.glob("environments/*/age_keys.txt"):
        os.remove(path)

    # read files environments/*/secret*
    # and make sure all of them change
    # when we re-encrypt
    old = {}
    for path in glob.glob("environments/*/secret*"):
        with open(path, "rb") as f:
            old[path] = f.read()

    reencrypt("")  # empty string means all environments
    new = {}
    for path in glob.glob("environments/*/secret*"):
        with open(path, "rb") as f:
            new[path] = f.read()

    for path in old:
        if path.endswith(".gpg"):
            # GPG will not be re-encrypted since we have no separate tracking
            # of keys.
            continue
        assert old[path] != new[path], f"File {path} not changed."

    assert set(old) == set(new)

    # Re-encrypt again without changing keys - files should not change
    old2 = {}
    for path in glob.glob("environments/*/secret*"):
        with open(path, "rb") as f:
            old2[path] = f.read()

    reencrypt("")
    new2 = {}
    for path in glob.glob("environments/*/secret*"):
        with open(path, "rb") as f:
            new2[path] = f.read()

    for path in old2:
        assert old2[path] == new2[path], (
            f"File {path} changed without key change"
        )

    assert set(old2) == set(new2)


@pytest.mark.skipif(
    sys.version_info < (3, 7),
    reason="age is not available with python<3.7.",
)
def test_manage__reencrypt__force(tmp_path, monkeypatch):
    """It re-encrypts all files when force=True even if keys have not changed."""
    shutil.copytree(
        "examples/tutorial-secrets",
        tmp_path / "tutorial-secrets",
        symlinks=True,
    )

    monkeypatch.chdir(tmp_path / "tutorial-secrets")

    # Read files before reencrypt
    old = {}
    for path in glob.glob("environments/*/secret*"):
        with open(path, "rb") as f:
            old[path] = f.read()

    # Force re-encrypt even though keys have not changed
    reencrypt("", force=True)

    new = {}
    for path in glob.glob("environments/*/secret*"):
        with open(path, "rb") as f:
            new[path] = f.read()

    for path in old:
        assert old[path] != new[path], (
            f"File {path} not changed with force=True."
        )

    assert set(old) == set(new)


def test_manage__decrypt_to_stdout__1(encrypted_file, capsys):
    """It decrypts a file and writes the content to stdout."""
    with GPGEncryptedFile(encrypted_file) as secret:
        with open(cleartext_file) as cleartext:
            # assert cleartext.read().strip() == secret.cleartext.strip()
            assert decrypt_to_stdout(str(encrypted_file)) == 0
            out, err = capsys.readouterr()
            assert out == cleartext.read()
            assert err == ""
