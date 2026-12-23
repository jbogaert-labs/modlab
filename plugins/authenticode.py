"""Reads the version of a Windows program and checks its signature, without Windows.

signer() accepts a file only when its Authenticode signature covers exactly these bytes and leads to a root certificate
that the system trusts (certifi). It does not look at expiry or revocation: a program keeps its signature after the
certificate has expired, and ModLab makes no internet request for this.
"""
from __future__ import annotations

import functools
import hashlib
import struct
import warnings

import certifi
from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

HASHES = {"608648016503040201": hashes.SHA256, "608648016503040202": hashes.SHA384, "608648016503040203": hashes.SHA512}     # by OID, in hex
SIGNED_DATA, INDIRECT_DATA = "2a864886f70d010702", "2b060104018237020104"
CONTENT_TYPE, MESSAGE_DIGEST = "2a864886f70d010903", "2a864886f70d010904"


class Invalid(ValueError):
    """Not a program, or without a good signature."""


# ---- the program ----------------------------------------------------------------------------------------------------------

def layout(head: bytes) -> dict:
    """Places in a 64-bit program, from its first 4 KB."""
    try:
        pe = struct.unpack_from("<I", head, 0x3C)[0]
        opt = pe + 24
        if head[:2] != b"MZ" or head[pe:pe + 4] != b"PE\0\0" or struct.unpack_from("<H", head, opt)[0] != 0x20B:
            raise Invalid("not a 64-bit Windows program")
        count, size = struct.unpack_from("<H", head, pe + 6)[0], struct.unpack_from("<H", head, pe + 20)[0]
        parts = [struct.unpack_from("<8sIIII", head, opt + size + 40 * i) for i in range(count)]
        return {"checksum": opt + 64, "cert_entry": opt + 144, "cert": struct.unpack_from("<II", head, opt + 144),
                "rsrc": next(((p[4], p[3]) for p in parts if p[0].rstrip(b"\0") == b".rsrc"), None)}
    except struct.error:
        raise Invalid("not a 64-bit Windows program") from None


def version_info(rsrc: bytes) -> dict:
    """{'version': (310, 9, 16, 0), 'text': {'InternalName': 'DLSS', ...}} from the resources of a program."""
    i = rsrc.find(b"\xbd\x04\xef\xfe")
    if i < 0 or i + 16 > len(rsrc):
        return {"version": None, "text": {}}
    ms, ls = struct.unpack_from("<II", rsrc, i + 8)
    text = {}
    for key in ("CompanyName", "FileDescription", "FileVersion", "InternalName", "ProductName"):
        k = key.encode("utf-16-le") + b"\0\0"
        at = rsrc.find(k)
        if at < 0:
            continue
        at += len(k)
        while rsrc[at:at + 2] == b"\0\0":
            at += 2
        end = at
        while end + 2 <= len(rsrc) and rsrc[end:end + 2] != b"\0\0":
            end += 2
        text[key] = rsrc[at:end].decode("utf-16-le", "replace")
    return {"version": (ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF), "text": text}


def read_version(f) -> dict:
    """version_info() of an open file. Reads the header and the resources, not the whole file."""
    r = layout(f.read(4096))["rsrc"]
    if not r or r[1] > 16 << 20:
        return {"version": None, "text": {}}
    f.seek(r[0])
    return version_info(f.read(r[1]))


# ---- the signature --------------------------------------------------------------------------------------------------------

def _der(b: bytes, at: int = 0):
    """(tag, content, whole element, place after it) of the DER element at this place."""
    try:
        tag, n, i = b[at], b[at + 1], at + 2
        if n & 0x80:
            k = n & 0x7F
            if not 1 <= k <= 4 or i + k > len(b):
                raise Invalid("damaged signature")
            n, i = int.from_bytes(b[i:i + k], "big"), i + k
    except IndexError:
        raise Invalid("damaged signature") from None
    if i + n > len(b):
        raise Invalid("damaged signature")
    return tag, b[i:i + n], b[at:i + n], i + n


def _items(b: bytes) -> list:
    out, at = [], 0
    while at < len(b):
        tag, body, whole, at = _der(b, at)
        out.append((tag, body, whole))
    return out


def file_hash(data: bytes, algorithm) -> bytes:
    """The hash Authenticode signs: everything except the checksum, the place of the signature and the signature itself."""
    p = layout(data[:4096])
    h, view = hashlib.new(algorithm.name), memoryview(data)
    for a, b in ((0, p["checksum"]), (p["checksum"] + 4, p["cert_entry"]), (p["cert_entry"] + 8, p["cert"][0])):
        h.update(view[a:b])
    return h.digest()


@functools.cache
def _roots() -> tuple:
    with open(certifi.where(), "rb") as f, warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return tuple(x509.load_pem_x509_certificates(f.read()))


def _issued(cert, issuer) -> bool:
    try:
        cert.verify_directly_issued_by(issuer)
        return bool(issuer.extensions.get_extension_for_class(x509.BasicConstraints).value.ca)
    except (ValueError, TypeError, InvalidSignature, x509.ExtensionNotFound):
        return False


def _trusted(cert, others, roots) -> bool:
    for _ in range(5):
        if any(_issued(cert, r) for r in roots):
            return True
        cert = next((c for c in others if c != cert and _issued(cert, c)), None)
        if cert is None:
            return False
    return False


def signer(data: bytes, roots=None) -> str:
    """The organisation that signed this program. Raises Invalid when there is no signature or when it does not fit."""
    at, size = layout(data[:4096])["cert"]
    if not size:
        raise Invalid("not signed")
    if at + size != len(data) or size < 8:
        raise Invalid("something was added after the signature")
    length, _, kind = struct.unpack_from("<IHH", data, at)
    if kind != 2 or not 8 < length <= size or size - length >= 8:
        raise Invalid("damaged signature")
    try:
        return _signer(data, data[at + 8:at + length], _roots() if roots is None else roots)
    except Invalid:
        raise
    except Exception:   # noqa: BLE001  whatever a made-up certificate trips over: not accepted
        raise Invalid("damaged signature") from None


def _signer(data: bytes, blob: bytes, roots) -> str:
    kind, wrapped = _items(_der(blob)[1])[:2]
    if kind[1].hex() != SIGNED_DATA:
        raise Invalid("damaged signature")
    parts = _items(_der(wrapped[1])[1])
    inner = _items(parts[2][1])
    if inner[0][1].hex() != INDIRECT_DATA:
        raise Invalid("damaged signature")
    content = _der(inner[1][1])[1]
    alg, digest = _items(_items(content)[1][1])
    if file_hash(data, HASHES[_items(alg[1])[0][1].hex()]()) != digest[1]:
        raise Invalid("the file was changed after it was signed")

    infos = _items(parts[-1][1])
    if len(infos) != 1:
        raise Invalid("damaged signature")
    info = _items(infos[0][1])
    algorithm = HASHES[_items(info[2][1])[0][1].hex()]()
    if info[3][0] != 0xA0:
        raise Invalid("damaged signature")
    attributes = {}
    for _, body, _ in _items(info[3][1]):
        name, values = _items(body)
        attributes[name[1].hex()] = _items(values[1])[0][1]
    if attributes[CONTENT_TYPE].hex() != INDIRECT_DATA or attributes[MESSAGE_DIGEST] != hashlib.new(algorithm.name, content).digest():
        raise Invalid("damaged signature")

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        certs = [x509.load_der_x509_certificate(whole) for tag, _, whole in _items(next(b for t, b, _ in parts if t == 0xA0)) if tag == 0x30]
    issuer, serial = _items(info[1][1])
    cert = next(c for c in certs if c.serial_number == int.from_bytes(serial[1], "big") and c.issuer.public_bytes() == issuer[2])
    try:
        # the attributes are signed as a SET, but stored with another tag
        cert.public_key().verify(info[5][1], b"\x31" + info[3][2][1:], padding.PKCS1v15(), algorithm)
        usage = cert.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    except (InvalidSignature, TypeError, AttributeError, x509.ExtensionNotFound):
        raise Invalid("the signature is not right") from None
    if ExtendedKeyUsageOID.CODE_SIGNING not in usage or not _trusted(cert, certs, roots):
        raise Invalid("signed by an unknown party")
    names = cert.subject.get_attributes_for_oid(NameOID.ORGANIZATION_NAME)
    return str(names[0].value) if names else ""
