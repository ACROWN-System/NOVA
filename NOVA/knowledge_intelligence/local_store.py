"""Windows DPAPI-backed encrypted local knowledge storage.

The logical knowledge API remains SQLiteKnowledgeStore-compatible. On Windows,
the database is held in process memory and an authenticated Windows DPAPI blob
is written atomically on close. DPAPI protection is bound to the current Windows
user profile; it is not portable to another Windows account.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import sqlite3
import tempfile
from typing import Protocol

from .store import SQLiteKnowledgeStore

_MAGIC = b"NOVA-DPAPI-STORE-1\n"
_MAX_STORE_BYTES = 512 * 1024 * 1024


class BlobProtector(Protocol):
    def protect(self, data: bytes) -> bytes: ...
    def unprotect(self, data: bytes) -> bytes: ...


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_byte)),
    ]


class WindowsDPAPIProtector:
    """Protect bytes using CryptProtectData for the current Windows user."""

    def __init__(self) -> None:
        if os.name != "nt":
            raise OSError("Windows DPAPI protection is available only on Windows.")
        self._crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._crypt32.CryptProtectData.argtypes = [
            ctypes.POINTER(_DATA_BLOB), wintypes.LPCWSTR,
            ctypes.POINTER(_DATA_BLOB), wintypes.LPVOID,
            wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(_DATA_BLOB),
        ]
        self._crypt32.CryptProtectData.restype = wintypes.BOOL
        self._crypt32.CryptUnprotectData.argtypes = [
            ctypes.POINTER(_DATA_BLOB), ctypes.POINTER(wintypes.LPWSTR),
            ctypes.POINTER(_DATA_BLOB), wintypes.LPVOID,
            wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(_DATA_BLOB),
        ]
        self._crypt32.CryptUnprotectData.restype = wintypes.BOOL
        self._kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        self._kernel32.LocalFree.restype = ctypes.c_void_p

    @staticmethod
    def _input_blob(data: bytes):
        if not isinstance(data, bytes):
            raise TypeError("DPAPI input must be bytes.")
        if not data or len(data) > _MAX_STORE_BYTES:
            raise ValueError("DPAPI input is empty or exceeds the 512 MiB limit.")
        buffer = ctypes.create_string_buffer(data)
        blob = _DATA_BLOB(
            len(data),
            ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)),
        )
        return buffer, blob

    def protect(self, data: bytes) -> bytes:
        buffer, input_blob = self._input_blob(data)
        output_blob = _DATA_BLOB()
        ok = self._crypt32.CryptProtectData(
            ctypes.byref(input_blob),
            "NOVA local knowledge database",
            None, None, None, 0x1,  # CRYPTPROTECT_UI_FORBIDDEN
            ctypes.byref(output_blob),
        )
        if not ok:
            raise OSError(ctypes.get_last_error(), "Windows DPAPI encryption failed.")
        try:
            return ctypes.string_at(output_blob.pbData, output_blob.cbData)
        finally:
            if output_blob.pbData:
                self._kernel32.LocalFree(ctypes.cast(output_blob.pbData, ctypes.c_void_p))
            del buffer

    def unprotect(self, data: bytes) -> bytes:
        buffer, input_blob = self._input_blob(data)
        output_blob = _DATA_BLOB()
        description = wintypes.LPWSTR()
        ok = self._crypt32.CryptUnprotectData(
            ctypes.byref(input_blob),
            ctypes.byref(description),
            None, None, None, 0x1,  # CRYPTPROTECT_UI_FORBIDDEN
            ctypes.byref(output_blob),
        )
        if not ok:
            raise OSError(
                ctypes.get_last_error(),
                "Windows DPAPI decryption failed; this file may belong to another Windows user.",
            )
        try:
            return ctypes.string_at(output_blob.pbData, output_blob.cbData)
        finally:
            if output_blob.pbData:
                self._kernel32.LocalFree(ctypes.cast(output_blob.pbData, ctypes.c_void_p))
            if description:
                self._kernel32.LocalFree(ctypes.cast(description, ctypes.c_void_p))
            del buffer


class DPAPIEncryptedKnowledgeStore(SQLiteKnowledgeStore):
    """SQLite-compatible store persisted only as an encrypted DPAPI snapshot."""

    encryption_mode = "windows_dpapi_user"

    def __init__(self, database: str | Path, *, protector: BlobProtector | None = None) -> None:
        self.path = Path(database).expanduser().resolve()
        self._protector = protector or WindowsDPAPIProtector()
        self._closed = False
        super().__init__(":memory:")
        self.encryption_mode = "windows_dpapi_user"
        self._db.execute("PRAGMA temp_store = MEMORY")
        self._db.execute("PRAGMA secure_delete = ON")
        try:
            if self.path.exists():
                if not self.path.is_file():
                    raise RuntimeError("Encrypted knowledge-store path is not a regular file.")
                if self.path.stat().st_size > _MAX_STORE_BYTES:
                    raise RuntimeError("Encrypted knowledge store exceeds the 512 MiB limit.")
                raw = self.path.read_bytes()
                if not raw.startswith(_MAGIC):
                    raise RuntimeError(
                        "Refusing to open a plaintext or unknown database as an encrypted store. "
                        "Use an explicit migration before replacing it."
                    )
                plaintext = self._protector.unprotect(raw[len(_MAGIC):])
                if not isinstance(plaintext, bytes) or not plaintext or len(plaintext) > _MAX_STORE_BYTES:
                    raise RuntimeError("Decrypted knowledge-store snapshot is invalid or oversized.")
                self._db.deserialize(plaintext)
                self._db.row_factory = sqlite3.Row
                self._db.execute("PRAGMA foreign_keys = ON")
                self._db.execute("PRAGMA temp_store = MEMORY")
                self._db.execute("PRAGMA secure_delete = ON")
                fts_row = self._db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='records_fts'"
                ).fetchone()
                self.fts_available = fts_row is not None
                self._backfill_source_index()
                self._backfill_retention_index()
        except Exception:
            super().close()
            self._closed = True
            raise

    def _persist_encrypted(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if os.name != "nt":
            try:
                self.path.parent.chmod(0o700)
            except OSError:
                pass
        plaintext = self._db.serialize()
        if not plaintext or len(plaintext) > _MAX_STORE_BYTES:
            raise RuntimeError("SQLite snapshot is empty or exceeds the 512 MiB limit.")
        protected = self._protector.protect(plaintext)
        if not isinstance(protected, bytes) or not protected:
            raise RuntimeError("DPAPI protector returned an empty encrypted snapshot.")

        temporary_name: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                prefix=f".{self.path.name}.",
                suffix=".tmp",
                dir=self.path.parent,
                delete=False,
            ) as handle:
                temporary_name = handle.name
                handle.write(_MAGIC)
                handle.write(protected)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_name, self.path)
            temporary_name = None
            if os.name != "nt":
                try:
                    self.path.chmod(0o600)
                except OSError:
                    pass
        except OSError:
            raise RuntimeError("Encrypted knowledge-store snapshot could not be saved atomically.") from None
        finally:
            if temporary_name is not None:
                try:
                    os.unlink(temporary_name)
                except OSError:
                    pass

    def close(self) -> None:
        if self._closed:
            return
        try:
            self._persist_encrypted()
        finally:
            super().close()
            self._closed = True


def open_local_knowledge_store(
    database: str | Path,
    *,
    encrypted: bool | None = None,
    protector: BlobProtector | None = None,
):
    """Choose DPAPI by default on Windows; use standard SQLite on other platforms."""
    use_encryption = os.name == "nt" if encrypted is None else encrypted
    if not isinstance(use_encryption, bool):
        raise ValueError("encrypted must be a boolean or None.")
    if use_encryption:
        return DPAPIEncryptedKnowledgeStore(database, protector=protector)
    return SQLiteKnowledgeStore(str(Path(database).expanduser()))
