"""Makes small Windows programs with a version and an Authenticode signature of a made-up certificate, for the tests."""
import datetime
import hashlib
import struct
from collections import namedtuple

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.serialization import Encoding
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

Who = namedtuple("Who", "cert key")
SHA256, RSA = bytes.fromhex("0609608648016503040201"), bytes.fromhex("06092a864886f70d010101")
INDIRECT = bytes.fromhex("060a2b060104018237020104")


def der(tag: int, *parts: bytes) -> bytes:
    body = b"".join(parts)
    n = len(body)
    size = bytes([n]) if n < 128 else bytes([0x80 + (n.bit_length() + 7) // 8]) + n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([tag]) + size + body


def certificate(name: str, issuer: Who | None = None, ca: bool = False, usage=ExtendedKeyUsageOID.CODE_SIGNING) -> Who:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    who = x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, name)])
    day = datetime.datetime(2020, 1, 1)
    b = (x509.CertificateBuilder().subject_name(who).issuer_name(issuer.cert.subject if issuer else who).public_key(key.public_key())
         .serial_number(x509.random_serial_number()).not_valid_before(day).not_valid_after(day + datetime.timedelta(days=365))
         .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True))
    if not ca:
        b = b.add_extension(x509.ExtendedKeyUsage([usage]), critical=False)
    return Who(b.sign(issuer.key if issuer else key, hashes.SHA256()), key)


def program(version=(310, 9, 16, 0), filler=b"", **text) -> bytes:
    """A 64-bit program with only resources. text: FileVersion, InternalName and so on."""
    rsrc = b"\xbd\x04\xef\xfe" + struct.pack("<III", 0x10000, version[0] << 16 | version[1], version[2] << 16 | version[3]) + b"\0" * 32
    for k, v in text.items():
        rsrc += (k + "\0").encode("utf-16-le") + b"\0\0" * (len(k) % 2) + (v + "\0").encode("utf-16-le")
    rsrc += filler
    rsrc += b"\0" * (-len(rsrc) % 8)
    head = bytearray(1024)
    head[:2] = b"MZ"
    struct.pack_into("<I", head, 0x3C, 128)
    head[128:132] = b"PE\0\0"
    struct.pack_into("<HH", head, 132, 0x8664, 1)
    struct.pack_into("<H", head, 148, 240)
    struct.pack_into("<H", head, 152, 0x20B)
    struct.pack_into("<8sIIII", head, 152 + 240, b".rsrc", len(rsrc), 4096, len(rsrc), 1024)
    return bytes(head) + rsrc


def sign(data: bytes, by: Who, *chain: Who) -> bytes:
    """data with an Authenticode signature behind it."""
    from plugins import authenticode as A
    head = bytearray(data)
    struct.pack_into("<I", head, 152 + 144, len(data))      # so that the hash stops at the right place
    algorithm = der(0x30, SHA256, b"\x05\0")
    content = der(0x30, der(0x30, bytes.fromhex("060a2b06010401823702010f"), der(0x30)),
                  der(0x30, algorithm, der(0x04, A.file_hash(bytes(head), hashes.SHA256()))))
    digest = hashlib.sha256(A._der(content)[1]).digest()
    attributes = der(0x30, bytes.fromhex("06092a864886f70d010903"), der(0x31, INDIRECT)) + \
        der(0x30, bytes.fromhex("06092a864886f70d010904"), der(0x31, der(0x04, digest)))
    signature = by.key.sign(der(0x31, attributes), padding.PKCS1v15(), hashes.SHA256())
    serial = by.cert.serial_number
    info = der(0x30, b"\x02\x01\x01", der(0x30, by.cert.issuer.public_bytes(), der(0x02, serial.to_bytes(serial.bit_length() // 8 + 1, "big"))),
               algorithm, der(0xA0, attributes), der(0x30, RSA, b"\x05\0"), der(0x04, signature))
    signed = der(0x30, b"\x02\x01\x01", der(0x31, algorithm), der(0x30, INDIRECT, der(0xA0, content)),
                 der(0xA0, *(w.cert.public_bytes(Encoding.DER) for w in (by, *chain))), der(0x31, info))
    blob = der(0x30, bytes.fromhex("06092a864886f70d010702"), der(0xA0, signed))
    blob += b"\0" * (-(len(blob) + 8) % 8)
    struct.pack_into("<I", head, 152 + 148, len(blob) + 8)
    return bytes(head) + struct.pack("<IHH", len(blob) + 8, 0x200, 2) + blob
