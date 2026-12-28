"""macOS Keychain items for model keys are locked to the FormaMill engine binary.

Every test works in a throwaway keychain created under pytest's tmp_path; the user's login keychain is
never read or written."""
import ctypes as C
import os
import secrets
import subprocess
import sys

import pytest

from formamill import agent_credentials as cred

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="macOS Keychain only")


@pytest.fixture
def keychain(tmp_path):
    path = str(tmp_path / "formamill-test.keychain-db")
    password = secrets.token_hex(16)
    before = subprocess.run(["security", "list-keychains", "-d", "user"], capture_output=True, text=True).stdout
    subprocess.run(["security", "create-keychain", "-p", password, path], check=True, capture_output=True)
    subprocess.run(["security", "unlock-keychain", "-p", password, path], check=True, capture_output=True)
    security = C.CDLL("/System/Library/Frameworks/Security.framework/Security")
    security.SecKeychainOpen.argtypes = [C.c_char_p, C.POINTER(C.c_void_p)]
    ref = C.c_void_p()
    assert security.SecKeychainOpen(path.encode(), C.byref(ref)) == 0
    try:
        yield path, ref.value
    finally:
        subprocess.run(["security", "delete-keychain", path], capture_output=True)
        # restore the user's search list exactly as it was
        listed = [line.strip().strip('"') for line in before.splitlines() if line.strip()]
        subprocess.run(["security", "list-keychains", "-d", "user", "-s", *listed], capture_output=True)


def _acl(path):
    return subprocess.run(["security", "dump-keychain", "-a", path], capture_output=True, text=True,
                          check=True).stdout


def _decrypt_apps(dump):
    """Trusted application paths of the ACL entry that authorises decrypt (reading the secret)."""
    entries = dump.split("entry ")[1:]
    for entry in entries:
        if "decrypt" in entry.split("\n", 2)[1]:
            lines = entry.splitlines()
            head = next(i for i, line in enumerate(lines) if "applications" in line)
            if "<null>" in lines[head]:
                return None                                   # any application
            count = int(lines[head].split("(")[1].split(")")[0])
            return [lines[head + 1 + i].split(":", 1)[1].strip().split(" (")[0] for i in range(count)]
    raise AssertionError("no decrypt ACL entry")


def test_set_locks_item_to_one_engine_and_reads_back(keychain):
    path, ref = keychain
    exe = os.path.realpath(sys.executable)
    cred._mac("set", "FormaMill.Model:test:a", "sk-test-1", keychain=ref, trusted=exe)
    assert cred._mac("get", "FormaMill.Model:test:a", None, keychain=ref, trusted=exe) == "sk-test-1"
    dump = _acl(path)
    assert cred.LABEL in dump
    assert [os.path.realpath(p) for p in _decrypt_apps(dump)] == [exe]


def test_non_formamill_process_gets_an_empty_trusted_list(keychain):
    path, ref = keychain
    cred._mac("set", "FormaMill.Model:test:b", "sk-test-2", keychain=ref, trusted=None)
    assert _decrypt_apps(_acl(path)) == []                    # every reader must be confirmed by the user


def test_set_replaces_and_clear_removes(keychain):
    path, ref = keychain
    exe = os.path.realpath(sys.executable)
    for value in ("sk-old", "sk-new"):
        cred._mac("set", "FormaMill.Model:test:c", value, keychain=ref, trusted=exe)
    assert cred._mac("get", "FormaMill.Model:test:c", None, keychain=ref, trusted=exe) == "sk-new"
    assert _acl(path).count('"FormaMill.Model:test:c"') == 1
    cred._mac("clear", "FormaMill.Model:test:c", None, keychain=ref, trusted=exe)
    assert cred._mac("get", "FormaMill.Model:test:c", None, keychain=ref, trusted=exe) is None
    cred._mac("clear", "FormaMill.Model:test:c", None, keychain=ref, trusted=exe)   # idempotent


def test_engine_detection(monkeypatch, tmp_path):
    app = tmp_path / "FreeCAD.app"
    binary = app / "Contents" / "Resources" / "bin" / "freecad"
    binary.parent.mkdir(parents=True)
    binary.write_text("")
    monkeypatch.setattr(cred, "_executable", lambda: os.path.realpath(binary))
    monkeypatch.setenv("FORMAMILL_RUNTIME", str(app / "Contents" / "Resources"))
    assert cred.formamill_engine() == os.path.realpath(binary)
    # The engine in the released app: FormaMill.app/Contents/Resources/engine.
    reduced = tmp_path / "FormaMill.app" / "Contents" / "Resources" / "engine"
    monkeypatch.setenv("FORMAMILL_RUNTIME", str(reduced))
    assert cred.formamill_engine() is None
    monkeypatch.setattr(cred, "_executable", lambda: os.path.realpath(reduced / "bin" / "freecad"))
    assert cred.formamill_engine() == os.path.realpath(reduced / "bin" / "freecad")
    monkeypatch.setenv("FORMAMILL_RUNTIME", str(tmp_path / "engine"))
    monkeypatch.setattr(cred, "_executable", lambda: os.path.realpath(tmp_path / "engine" / "bin" / "freecad"))
    assert cred.formamill_engine() is None      # not inside an application
    monkeypatch.setenv("FORMAMILL_RUNTIME", str(app / "Contents" / "Resources"))
    monkeypatch.setattr(cred, "_executable", lambda: "/usr/bin/python3")
    assert cred.formamill_engine() is None
    monkeypatch.delenv("FORMAMILL_RUNTIME")
    monkeypatch.setattr(cred, "_executable", lambda: os.path.realpath(binary))
    assert cred.formamill_engine() is None
