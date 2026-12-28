"""Read and write model credentials through the operating system."""

from __future__ import annotations

import ctypes as C
import re
import sys

_SECRET = re.compile(r"(?:^|_)(?:API_?KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIALS?)(?:_|$)", re.I)


def secret_names(names):
    """Environment credentials that output workers never need, such as FORMAMILL_LLM_API_KEY,
    FORMAMILL_MCP_HTTP_TOKEN or any other *_API_KEY / *_TOKEN / *_SECRET variable."""
    return sorted(name for name in names if _SECRET.search(name))


class CredentialError(RuntimeError):
    pass


LABEL = "FormaMill model credential"


def _executable():
    """Path of the running binary (the FreeCAD engine when FormaMill launched us)."""
    import os

    libc = C.CDLL(None)
    size = C.c_uint32(4096)
    buf = C.create_string_buffer(size.value)
    if libc._NSGetExecutablePath(buf, C.byref(size)) != 0:
        return None
    return os.path.realpath(buf.value.decode("utf-8"))


def formamill_engine():
    """The engine binary FormaMill runs in, or None when this process is not a FormaMill launch.

    The launcher exports FORMAMILL_RUNTIME (``FormaMill.app/Contents/Resources/engine``, or
    ``FreeCAD.app/Contents/Resources`` for a separate engine). Only a process whose own executable lives in that
    folder, inside an application, is treated as FormaMill; a developer shell, a plain
    Python interpreter or any other tool gets an empty trusted list, so macOS asks the user before it can
    read the key."""
    import os

    runtime = os.environ.get("FORMAMILL_RUNTIME")
    exe = _executable()
    if not runtime or not exe:
        return None
    runtime = os.path.realpath(runtime)
    bundled = runtime.endswith((".app/Contents/Resources", ".app/Contents/Resources/engine"))
    return exe if bundled and exe.startswith(runtime + os.sep) else None


def _fourcc(text):
    return int.from_bytes(text.encode("ascii"), "big")


def _mac(action, service, key, *, keychain=None, trusted=...):
    """Generic-password access in the macOS Keychain.

    New items are created with an explicit access list: only the FormaMill engine binary
    (``formamill_engine()``) may read the key without asking; every other application triggers the macOS
    confirmation prompt. Setting a key always deletes and recreates the item so an older item with the
    default creator ACL is replaced by the locked one."""
    from ctypes import c_char_p, c_int32, c_uint32, c_void_p, POINTER

    security = C.CDLL("/System/Library/Frameworks/Security.framework/Security")
    core = C.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    core.CFRelease.argtypes = [c_void_p]
    core.CFStringCreateWithCString.argtypes = [c_void_p, c_char_p, c_uint32]
    core.CFStringCreateWithCString.restype = c_void_p
    core.CFArrayCreate.argtypes = [c_void_p, POINTER(c_void_p), C.c_long, c_void_p]
    core.CFArrayCreate.restype = c_void_p
    signature = [c_void_p, c_uint32, c_char_p, c_uint32, c_char_p]
    security.SecKeychainFindGenericPassword.argtypes = signature + [
        POINTER(c_uint32), POINTER(c_void_p), POINTER(c_void_p),
    ]
    security.SecKeychainFindGenericPassword.restype = c_int32
    security.SecKeychainItemFreeContent.argtypes = [c_void_p, c_void_p]
    security.SecKeychainItemDelete.argtypes = [c_void_p]
    security.SecKeychainItemDelete.restype = c_int32
    security.SecTrustedApplicationCreateFromPath.argtypes = [c_char_p, POINTER(c_void_p)]
    security.SecTrustedApplicationCreateFromPath.restype = c_int32
    security.SecAccessCreate.argtypes = [c_void_p, c_void_p, POINTER(c_void_p)]
    security.SecAccessCreate.restype = c_int32
    security.SecKeychainItemCreateFromContent.argtypes = [
        c_uint32, c_void_p, c_uint32, c_void_p, c_void_p, c_void_p, POINTER(c_void_p)]
    security.SecKeychainItemCreateFromContent.restype = c_int32

    class Attribute(C.Structure):
        _fields_ = [("tag", c_uint32), ("length", c_uint32), ("data", c_void_p)]

    class AttributeList(C.Structure):
        _fields_ = [("count", c_uint32), ("attr", POINTER(Attribute))]

    if trusted is ...:
        trusted = formamill_engine()
    name = service.encode("utf-8")
    account = b"model"
    find_args = (keychain, len(name), name, len(account), account)
    data, item, length = c_void_p(), c_void_p(), c_uint32()
    owned = []
    status = security.SecKeychainFindGenericPassword(
        *find_args, C.byref(length) if action == "get" else None,
        C.byref(data) if action == "get" else None, C.byref(item),
    )
    try:
        if status == 0 and action == "get":
            return C.string_at(data, length.value).decode("utf-8")
        if status == 0:
            status = security.SecKeychainItemDelete(item)   # "clear", or "set" replacing an older ACL
        elif status == -25300:  # errSecItemNotFound
            status = 0
            if action == "get":
                return None
        if status == 0 and action == "set":
            apps = []
            if trusted:
                app = c_void_p()
                status = security.SecTrustedApplicationCreateFromPath(trusted.encode("utf-8"), C.byref(app))
                if status == 0:
                    owned.append(app.value)
                    apps.append(app.value)
            if status == 0:
                values = (c_void_p * max(1, len(apps)))(*apps)
                callbacks = C.addressof(C.c_char.in_dll(core, "kCFTypeArrayCallBacks"))
                array = core.CFArrayCreate(None, C.cast(values, POINTER(c_void_p)), len(apps), callbacks)
                label = core.CFStringCreateWithCString(None, LABEL.encode("utf-8"), 0x08000100)
                owned += [array, label]
                access = c_void_p()
                status = security.SecAccessCreate(label, array, C.byref(access))
            if status == 0:
                owned.append(access.value)
                raw = key.encode("utf-8")
                fields = [("svce", name), ("acct", account), ("labl", LABEL.encode("utf-8"))]
                buffers = [C.create_string_buffer(value, len(value)) for _, value in fields]
                attrs = (Attribute * len(fields))(*[
                    Attribute(_fourcc(tag), len(value), C.cast(buffer, c_void_p))
                    for (tag, value), buffer in zip(fields, buffers)])
                attr_list = AttributeList(len(fields), attrs)
                created = c_void_p()
                status = security.SecKeychainItemCreateFromContent(
                    _fourcc("genp"), C.byref(attr_list), len(raw), raw, keychain, access, C.byref(created))
                if created.value:
                    owned.append(created.value)
        if status:
            raise CredentialError("The macOS Keychain could not access the model credential.")
        return None
    finally:
        if data:
            security.SecKeychainItemFreeContent(None, data)
        if item:
            core.CFRelease(item)
        for ref in owned:
            if ref:
                core.CFRelease(ref)


def _windows(action, service, key):
    from ctypes import wintypes as W

    class Credential(C.Structure):
        _fields_ = [
            ("Flags", W.DWORD), ("Type", W.DWORD), ("TargetName", W.LPWSTR),
            ("Comment", W.LPWSTR), ("LastWritten", W.FILETIME), ("CredentialBlobSize", W.DWORD),
            ("CredentialBlob", C.c_void_p), ("Persist", W.DWORD), ("AttributeCount", W.DWORD),
            ("Attributes", C.c_void_p), ("TargetAlias", W.LPWSTR), ("UserName", W.LPWSTR),
        ]

    advapi = C.WinDLL("Advapi32", use_last_error=True)
    advapi.CredReadW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, C.POINTER(C.POINTER(Credential))]
    advapi.CredReadW.restype = W.BOOL
    advapi.CredWriteW.argtypes = [C.POINTER(Credential), W.DWORD]
    advapi.CredWriteW.restype = W.BOOL
    advapi.CredDeleteW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD]
    advapi.CredDeleteW.restype = W.BOOL
    advapi.CredFree.argtypes = [C.c_void_p]
    generic, local_machine, not_found = 1, 2, 1168
    if action == "get":
        item = C.POINTER(Credential)()
        if advapi.CredReadW(service, generic, 0, C.byref(item)):
            try:
                return C.string_at(item.contents.CredentialBlob, item.contents.CredentialBlobSize).decode("utf-8")
            finally:
                advapi.CredFree(item)
        if C.get_last_error() == not_found:
            return None
    elif action == "set":
        raw = key.encode("utf-8")
        blob = C.create_string_buffer(raw)
        item = Credential(Type=generic, TargetName=service, UserName="model", Persist=local_machine,
                          CredentialBlobSize=len(raw), CredentialBlob=C.cast(blob, C.c_void_p))
        if advapi.CredWriteW(C.byref(item), 0):
            return None
    elif advapi.CredDeleteW(service, generic, 0) or C.get_last_error() == not_found:
        return None
    raise CredentialError("Windows Credential Manager could not access the model credential.")


def credential(action, service, key=None):
    if sys.platform == "darwin":
        return _mac(action, service, key)
    if sys.platform == "win32":
        return _windows(action, service, key)
    if action != "get":
        raise CredentialError("Set the provider's API key in the environment on this platform.")
    return None
