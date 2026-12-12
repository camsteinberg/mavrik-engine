#!/usr/bin/env python3
"""Give a Windows DLL an embedded Authenticode signature, and check one.

  pesign.py sign FILE SUBJECT   sign FILE in place with a key and certificate made for this run, then check it
  pesign.py check FILE          check FILE's embedded signature: print what it holds, exit 1 on any problem

Why the engine signs a file. NVIDIA's DLSS loader, which games carry in their own code, opens
C:\\Windows\\System32\\nvngx.dll with CryptQueryObject and gives up on DLSS when the file has no embedded
signature. Wine copies the engine's lib/wine/x86_64-windows/nvngx.dll there (DXMT's, which maps DLSS onto
MetalFX), and DXMT builds it unsigned, so build-dxmt.sh signs it with this script.

What the signature claims: nothing. Each run makes a new 3072-bit RSA key in this process's memory, never
written anywhere, and a self-signed certificate for it, whose SUBJECT says plainly that it is no trust claim.
No Mac and no Windows machine trusts that certificate, and none should: the signature only makes the file
well-formed for the loader's check. There is no secret to keep, in this repository or in a release.

The format is Authenticode's (Microsoft, "Windows Authenticode Portable Executable Signature Format"): a
PKCS#7 SignedData whose content, an SpcIndirectDataContent, holds the SHA-256 digest of the file, in a
WIN_CERTIFICATE appended to the file and named by the security directory entry. The digest covers the file
up to that table, less the checksum field and the security directory entry, as Wine's wintrust computes it
(dlls/wintrust/softpub.c, SOFTPUB_HashPEFile). Signing pads the file to 8 bytes, appends the table and sets
those two fields; `sign` checks that every other byte is as it was, then reads the file back and checks it
as `check` does. A problem stops it with exit code 1 and leaves FILE unchanged.

Two runs on the same file give the same size and the same bytes up to the table but for the checksum: the
key, the certificate's serial number and both RSA signatures are new each time. The certificate's dates
are fixed (valid from 2026-12-01 to 2049-12-31), and the signature carries no signing time.
"""
import hashlib
import os
import secrets
import struct
import sys

OID_SIGNED_DATA = "1.2.840.113549.1.7.2"
OID_CONTENT_TYPE = "1.2.840.113549.1.9.3"
OID_MESSAGE_DIGEST = "1.2.840.113549.1.9.4"
OID_RSA = "1.2.840.113549.1.1.1"
OID_SHA256_RSA = "1.2.840.113549.1.1.11"
OID_SPC_INDIRECT = "1.3.6.1.4.1.311.2.1.4"
OID_SPC_PE_IMAGE = "1.3.6.1.4.1.311.2.1.15"
OID_SPC_OPUS = "1.3.6.1.4.1.311.2.1.12"
OID_SPC_STATEMENT = "1.3.6.1.4.1.311.2.1.11"
OID_SPC_INDIVIDUAL = "1.3.6.1.4.1.311.2.1.21"
OID_COMMON_NAME = "2.5.4.3"
OID_CODE_SIGNING = "1.3.6.1.5.5.7.3.3"
OID_SHA256 = "2.16.840.1.101.3.4.2.1"
# The digests a signature read by `check` may use (Apple's signed nvngx-on-metalfx.dll uses SHA-1).
DIGESTS = {"1.3.14.3.2.26": "sha1", OID_SHA256: "sha256", "2.16.840.1.101.3.4.2.2": "sha384",
           "2.16.840.1.101.3.4.2.3": "sha512"}
RSA_SIGNATURES = {OID_RSA: None, OID_SHA256_RSA: "sha256", "1.2.840.113549.1.1.5": "sha1"}
KEY_BITS = 3072
PUBLIC_EXPONENT = 65537
VALIDITY = (b"261201000000Z", b"491231235959Z")  # UTCTime, as RFC 5280 asks for dates up to 2049
WIN_CERT_REVISION_2 = 0x0200
WIN_CERT_TYPE_PKCS_SIGNED_DATA = 0x0002


class Problem(Exception):
    pass


# ---------------------------------------------------------------- DER

def tlv(tag, content):
    n = len(content)
    k = (n.bit_length() + 7) // 8
    head = bytes([n]) if n < 0x80 else bytes([0x80 | k]) + n.to_bytes(k, "big")
    return bytes([tag]) + head + content


def seq(*parts):
    return tlv(0x30, b"".join(parts))


def set_of(*parts):
    return tlv(0x31, b"".join(sorted(parts)))  # DER sorts a SET OF by encoding


def integer(n):
    return tlv(0x02, n.to_bytes(n.bit_length() // 8 + 1, "big"))  # positive: a leading zero when the top bit is set


def oid(dotted):
    nums = [int(x) for x in dotted.split(".")]
    out = bytes([40 * nums[0] + nums[1]])
    for n in nums[2:]:
        chunk = [n & 0x7F]
        n >>= 7
        while n:
            chunk.append(0x80 | (n & 0x7F))
            n >>= 7
        out += bytes(reversed(chunk))
    return tlv(0x06, out)


def alg_id(dotted):
    return seq(oid(dotted), b"\x05\x00")


class Item:
    """One DER element in buf: its tag, where its encoding starts (at) and where its content runs (start, end)."""

    def __init__(self, buf, at, limit):
        if at + 2 > limit:
            raise Problem(f"a DER element at {at} runs past its container")
        self.buf, self.at, self.tag = buf, at, buf[at]
        n = buf[at + 1]
        if n < 0x80:
            self.start, length = at + 2, n
        elif 1 <= n & 0x7F <= 4:
            k = n & 0x7F
            self.start, length = at + 2 + k, int.from_bytes(buf[at + 2:at + 2 + k], "big")
        else:
            raise Problem(f"a DER element at {at} has a length DER does not allow")
        self.end = self.start + length
        if self.end > limit:
            raise Problem(f"a DER element at {at} runs past its container")

    @property
    def content(self):
        return bytes(self.buf[self.start:self.end])

    @property
    def encoding(self):
        return bytes(self.buf[self.at:self.end])

    def children(self, tag=None):
        out, pos = [], self.start
        while pos < self.end:
            out.append(Item(self.buf, pos, self.end))
            pos = out[-1].end
        if tag is not None and any(c.tag != tag for c in out):
            raise Problem(f"a DER element at {self.at} holds an element that is not tag 0x{tag:02x}")
        return out

    def oid(self):
        if self.tag != 0x06 or not self.content:
            raise Problem(f"no object identifier at {self.at}")
        c = self.content
        nums, n = [c[0] // 40, c[0] % 40], 0
        for b in c[1:]:
            n = (n << 7) | (b & 0x7F)
            if not b & 0x80:
                nums.append(n)
                n = 0
        return ".".join(map(str, nums))


def der(buf):
    """The single DER element that is all of buf."""
    item = Item(buf, 0, len(buf))
    if item.end != len(buf):
        raise Problem(f"{len(buf) - item.end} bytes after the DER element")
    return item


def parts(item, *tags):
    """item's children, which must have exactly these tags (None: any)."""
    kids = item.children()
    if len(kids) < len(tags) or any(t is not None and k.tag != t for k, t in zip(kids, tags)):
        raise Problem(f"the DER element at {item.at} is not the expected structure")
    return kids


# ---------------------------------------------------------------- RSA

SMALL_PRIMES = [p for p in range(3, 3000, 2) if all(p % q for q in range(3, int(p ** 0.5) + 1, 2))]


def probably_prime(n, rounds=40):
    """Trial division by the small primes, then Miller-Rabin with random bases."""
    for p in SMALL_PRIMES:
        if n % p == 0:
            return n == p
    d, s = n - 1, 0
    while d % 2 == 0:
        d, s = d // 2, s + 1
    for _ in range(rounds):
        x = pow(secrets.randbelow(n - 3) + 2, d, n)
        if x in (1, n - 1):
            continue
        for _ in range(s - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def new_prime(bits):
    while True:
        # The top two bits set, so two such primes make a modulus of exactly 2 * bits bits.
        n = secrets.randbits(bits) | (3 << (bits - 2)) | 1
        if (n - 1) % PUBLIC_EXPONENT and probably_prime(n):
            return n


def new_key(bits=KEY_BITS):
    """(n, d): a new RSA key with PUBLIC_EXPONENT, held only in memory."""
    while True:
        p, q = new_prime(bits // 2), new_prime(bits // 2)
        if p != q and (p * q).bit_length() == bits:
            return p * q, pow(PUBLIC_EXPONENT, -1, (p - 1) * (q - 1))


def digest_block(digest_oid, digest, size):
    """PKCS#1 v1.5's signature block (RFC 8017, EMSA-PKCS1-v1_5) for a digest, size bytes long."""
    info = seq(alg_id(digest_oid), tlv(0x04, digest))
    if size < len(info) + 11:
        raise Problem("the RSA key is too short for the digest")
    return b"\x00\x01" + b"\xff" * (size - len(info) - 3) + b"\x00" + info


def rsa_sign(key, message):
    n, d = key
    size = (n.bit_length() + 7) // 8
    block = digest_block(OID_SHA256, hashlib.sha256(message).digest(), size)
    signature = pow(int.from_bytes(block, "big"), d, n).to_bytes(size, "big")
    if not rsa_verifies(n, PUBLIC_EXPONENT, OID_SHA256, message, signature):
        raise Problem("the RSA signature just made does not verify")
    return signature


def rsa_verifies(n, e, digest_oid, message, signature):
    size = (n.bit_length() + 7) // 8
    if len(signature) != size or int.from_bytes(signature, "big") >= n:
        return False
    digest = hashlib.new(DIGESTS[digest_oid], message).digest()
    return pow(int.from_bytes(signature, "big"), e, n).to_bytes(size, "big") == digest_block(digest_oid, digest, size)


# ---------------------------------------------------------------- PE

def pe_fields(data):
    """(offset of the checksum field, offset of the security directory entry) in a PE file."""
    if len(data) < 0x40 or data[:2] != b"MZ":
        raise Problem("not an MZ file")
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe:pe + 4] != b"PE\0\0":
        raise Problem("no PE header")
    opt = pe + 24
    magic = struct.unpack_from("<H", data, opt)[0]
    if magic not in (0x10B, 0x20B):
        raise Problem(f"unknown optional header 0x{magic:x}")
    count_at = opt + (108 if magic == 0x20B else 92)
    if struct.unpack_from("<I", data, count_at)[0] <= 4:
        raise Problem("the optional header has no security directory entry")
    return opt + 64, count_at + 4 + 4 * 8


def image_digest(data, name, checksum_at, security_at, end):
    h = hashlib.new(name)
    h.update(data[:checksum_at])
    h.update(data[checksum_at + 4:security_at])
    h.update(data[security_at + 8:end])
    return h.digest()


def pe_checksum(data, checksum_at):
    """The PE checksum (imagehlp's CheckSumMappedFile): the file's 16-bit words folded, plus its length."""
    buf = data[:checksum_at] + b"\0\0\0\0" + data[checksum_at + 4:]
    if len(buf) % 2:
        buf += b"\0"
    total = sum(struct.unpack("<%dH" % (len(buf) // 2), buf))
    while total > 0xFFFF:
        total = (total & 0xFFFF) + (total >> 16)
    return (total + len(data)) & 0xFFFFFFFF


# ---------------------------------------------------------------- making a signature

def certificate(key, subject):
    """A self-signed X.509 v3 certificate for key: code signing, not a certificate authority."""
    n, _ = key
    name = seq(set_of(seq(oid(OID_COMMON_NAME), tlv(0x0C, subject.encode()))))
    public_key = seq(integer(n), integer(PUBLIC_EXPONENT))
    extensions = tlv(0xA3, seq(
        seq(oid("2.5.29.14"), tlv(0x04, tlv(0x04, hashlib.sha1(public_key).digest()))),  # key identifier
        seq(oid("2.5.29.19"), tlv(0x01, b"\xff"), tlv(0x04, seq())),  # basic constraints, critical: not a CA
        seq(oid("2.5.29.15"), tlv(0x01, b"\xff"), tlv(0x04, tlv(0x03, b"\x07\x80"))),  # key usage, critical: signing
        seq(oid("2.5.29.37"), tlv(0x04, seq(oid(OID_CODE_SIGNING)))),  # extended key usage: code signing
    ))
    serial = secrets.randbits(126) | (1 << 126)  # 127 bits: always 16 bytes, positive
    tbs = seq(tlv(0xA0, integer(2)), integer(serial), alg_id(OID_SHA256_RSA), name,
              seq(*(tlv(0x17, t) for t in VALIDITY)), name, seq(alg_id(OID_RSA), tlv(0x03, b"\0" + public_key)),
              extensions)
    return seq(tbs, alg_id(OID_SHA256_RSA), tlv(0x03, b"\0" + rsa_sign(key, tbs)))


def signed(data, subject):
    """data, a PE file without a signature, with one embedded."""
    checksum_at, security_at = pe_fields(data)
    if struct.unpack_from("<II", data, security_at) != (0, 0):
        raise Problem("the file already has a security directory entry")
    out = bytearray(data) + b"\0" * (-len(data) % 8)  # the table starts 8-aligned; the padding is part of the digest
    table = len(out)

    # SpcIndirectDataContent: "a PE image" (SpcPeImageData with the obsolete file link Windows' signers write),
    # and its digest. The message digest attribute covers this content without its own tag and length.
    obsolete = "<<<Obsolete>>>".encode("utf-16-be")
    pe_image = seq(tlv(0x03, b"\x00"), tlv(0xA0, tlv(0xA2, tlv(0x80, obsolete))))
    indirect = seq(seq(oid(OID_SPC_PE_IMAGE), pe_image),
                   seq(alg_id(OID_SHA256), tlv(0x04, image_digest(bytes(out), "sha256", checksum_at, security_at, table))))
    attributes = set_of(
        seq(oid(OID_CONTENT_TYPE), set_of(oid(OID_SPC_INDIRECT))),
        seq(oid(OID_SPC_STATEMENT), set_of(seq(oid(OID_SPC_INDIVIDUAL)))),
        seq(oid(OID_SPC_OPUS), set_of(seq())),
        seq(oid(OID_MESSAGE_DIGEST), set_of(tlv(0x04, hashlib.sha256(der(indirect).content).digest()))))

    key = new_key()
    cert = certificate(key, subject)
    tbs = parts(der(cert), 0x30)[0]
    serial, _, issuer = parts(tbs, 0xA0, 0x02, 0x30, 0x30)[1:4]
    signer = seq(integer(1), seq(issuer.encoding, serial.encoding), alg_id(OID_SHA256),
                 b"\xA0" + attributes[1:], alg_id(OID_RSA), tlv(0x04, rsa_sign(key, attributes)))
    pkcs7 = seq(oid(OID_SIGNED_DATA), tlv(0xA0, seq(
        integer(1), set_of(alg_id(OID_SHA256)), seq(oid(OID_SPC_INDIRECT), tlv(0xA0, indirect)),
        tlv(0xA0, cert), set_of(signer))))

    entry = pkcs7 + b"\0" * (-len(pkcs7) % 8)
    win_cert = struct.pack("<IHH", 8 + len(entry), WIN_CERT_REVISION_2, WIN_CERT_TYPE_PKCS_SIGNED_DATA) + entry
    struct.pack_into("<II", out, security_at, table, len(win_cert))
    out += win_cert
    struct.pack_into("<I", out, checksum_at, pe_checksum(bytes(out), checksum_at))
    return bytes(out)


def changed_outside_signature(before, after):
    """True when after differs from before (padded to 8 bytes) anywhere below the table but in the two fields
    signing sets: the checksum and the security directory entry."""
    checksum_at, security_at = pe_fields(before)
    padded = before + b"\0" * (-len(before) % 8)

    def rest(b):
        return b[:checksum_at] + b[checksum_at + 4:security_at] + b[security_at + 8:len(padded)]
    return rest(padded) != rest(after)


# ---------------------------------------------------------------- reading a signature

def read_signature(data):
    """What the file's embedded signature holds; Problem when it has none or it is not well formed."""
    checksum_at, security_at = pe_fields(data)
    table, size = struct.unpack_from("<II", data, security_at)
    if not size:
        raise Problem("has no embedded signature (the security directory entry is empty)")
    if table % 8 or table + size != len(data):
        raise Problem(f"the certificate table ({size} bytes at {table}) is not 8-aligned at the end of the file "
                      f"({len(data)} bytes)")
    length, revision, kind = struct.unpack_from("<IHH", data, table)
    if (length, revision, kind) != (size, WIN_CERT_REVISION_2, WIN_CERT_TYPE_PKCS_SIGNED_DATA):
        raise Problem(f"the WIN_CERTIFICATE says {length} bytes, revision 0x{revision:04x}, type {kind}")
    blob = data[table + 8:table + length]
    content_info = Item(blob, 0, len(blob))
    if blob[content_info.end:].strip(b"\0"):
        raise Problem("the certificate table holds more than one PKCS#7 signature")
    kind, wrapped = parts(content_info, 0x06, 0xA0)[:2]
    if kind.oid() != OID_SIGNED_DATA:
        raise Problem("the PKCS#7 content is not SignedData")
    signed_data = parts(wrapped, 0x30)[0]
    kids = signed_data.children()
    encap = parts(signed_data, 0x02, 0x31, 0x30)[2]
    certs = [c for c in kids[3:] if c.tag == 0xA0]
    signers = kids[-1].children(0x30) if kids[-1].tag == 0x31 else []
    if not certs or len(signers) != 1:
        raise Problem(f"SignedData has {len(certs)} certificate sets and {len(signers)} signers, not 1 and 1")
    content_type, content = parts(encap, 0x06, 0xA0)[:2]
    if content_type.oid() != OID_SPC_INDIRECT:
        raise Problem("the signed content is not an SpcIndirectDataContent")
    indirect = parts(content, 0x30)[0]
    image_type, digest_info = parts(indirect, 0x30, 0x30)[:2]
    if parts(image_type, 0x06)[0].oid() != OID_SPC_PE_IMAGE:
        raise Problem("the signed content does not describe a PE image")
    digest_alg, embedded = parts(digest_info, 0x30, 0x04)[:2]
    digest_oid = parts(digest_alg, 0x06)[0].oid()
    if digest_oid not in DIGESTS:
        raise Problem(f"the image digest uses {digest_oid}, which this script does not know")

    signer = signers[0]
    s = signer.children()
    if len(s) < 6 or [x.tag for x in s[:3]] != [0x02, 0x30, 0x30] or s[3].tag != 0xA0:
        raise Problem("the signer has no signed attributes")
    issuer, serial = parts(s[1], 0x30, 0x02)[:2]
    signer_digest = parts(s[2], 0x06)[0].oid()
    signature_alg = parts(s[4], 0x06)[0].oid()
    if s[5].tag != 0x04 or signer_digest not in DIGESTS or signature_alg not in RSA_SIGNATURES:
        raise Problem(f"the signer uses digest {signer_digest} and signature {signature_alg}, not RSA with a known digest")
    attributes = {}
    for a in s[3].children(0x30):
        a_type, values = parts(a, 0x06, 0x31)[:2]
        attributes[a_type.oid()] = values.children()

    # The signer's certificate, found by issuer and serial number.
    signer_cert = None
    for c in certs[0].children(0x30):
        tbs = parts(c, 0x30, 0x30, 0x03)[0]
        f = tbs.children()
        i = 1 if f[0].tag == 0xA0 else 0
        if f[i + 2].encoding == issuer.encoding and f[i].encoding == serial.encoding:
            signer_cert = (c, tbs, f[i:])
    if signer_cert is None:
        raise Problem("no certificate in the signature matches the signer's issuer and serial number")
    cert, tbs, f = signer_cert
    spki = parts(f[5], 0x30, 0x03)
    if parts(spki[0], 0x06)[0].oid() != OID_RSA or spki[1].content[:1] != b"\0":
        raise Problem("the signer's certificate does not hold an RSA key")
    n_item, e_item = parts(der(spki[1].content[1:]), 0x02, 0x02)[:2]
    name = [x for rdn in f[4].children(0x31) for x in rdn.children(0x30)
            if parts(x, 0x06)[0].oid() == OID_COMMON_NAME]
    return {
        "checksum_at": checksum_at, "table": table, "size": size, "digest_oid": digest_oid,
        "embedded": embedded.content, "indirect": indirect.content, "attributes": attributes,
        "signed_attributes": b"\x31" + s[3].encoding[1:], "signer_digest": signer_digest,
        "signature_alg": signature_alg, "signature": s[5].content,
        "n": int.from_bytes(n_item.content, "big"), "e": int.from_bytes(e_item.content, "big"),
        "self_signed": f[2].encoding == f[4].encoding, "cert": cert, "tbs": tbs,
        "subject": parts(name[0], 0x06, None)[1].content.decode("utf-8", "replace") if name else None,
    }


def signature_problems(data):
    """([problems], read): an empty list when data's embedded signature is whole, its digests match the
    file and the signer's RSA signature verifies with its certificate (and a self-signed certificate's own)."""
    try:
        r = read_signature(data)
    except (Problem, IndexError, ValueError, KeyError, struct.error) as e:
        return [str(e) if isinstance(e, Problem) else f"the signature does not parse ({e!r})"], None
    problems = []
    _, security_at = pe_fields(data)
    if image_digest(data, DIGESTS[r["digest_oid"]], r["checksum_at"], security_at, r["table"]) != r["embedded"]:
        problems.append("the image digest in the signature is not the file's")
    content_types = [v.oid() for v in r["attributes"].get(OID_CONTENT_TYPE, []) if v.tag == 0x06]
    if content_types != [OID_SPC_INDIRECT]:
        problems.append("the signer's content type attribute is not SpcIndirectDataContent")
    message = [v.content for v in r["attributes"].get(OID_MESSAGE_DIGEST, []) if v.tag == 0x04]
    if message != [hashlib.new(DIGESTS[r["signer_digest"]], r["indirect"]).digest()]:
        problems.append("the signer's message digest is not the signed content's")
    if not rsa_verifies(r["n"], r["e"], r["signer_digest"], r["signed_attributes"], r["signature"]):
        problems.append("the signer's RSA signature does not verify with its certificate")
    if r["self_signed"]:
        cert = parts(r["cert"], 0x30, 0x30, 0x03)
        alg = parts(cert[1], 0x06)[0].oid()
        if RSA_SIGNATURES.get(alg) is None or cert[2].content[:1] != b"\0" or not rsa_verifies(
                r["n"], r["e"], next(k for k, v in DIGESTS.items() if v == RSA_SIGNATURES[alg]),
                r["tbs"].encoding, cert[2].content[1:]):
            problems.append("the self-signed certificate's own signature does not verify")
    if struct.unpack_from("<I", data, r["checksum_at"])[0] != pe_checksum(data, r["checksum_at"]):
        problems.append("the PE checksum is not the file's")
    return problems, r


# ---------------------------------------------------------------- commands

def sign(path, subject):
    before = open(path, "rb").read()
    try:
        after = signed(before, subject)
    except Problem as e:
        sys.exit(f"pesign.py: cannot sign {path}: {e}")
    if changed_outside_signature(before, after):
        sys.exit(f"pesign.py: signing {path} changed bytes outside the checksum and the security directory entry")
    tmp = path + ".signing"
    with open(tmp, "wb") as f:
        f.write(after)
    written = open(tmp, "rb").read()
    problems, r = signature_problems(written)
    if written != after or problems:
        os.remove(tmp)
        sys.exit(f"pesign.py: the signed {path} does not check: " + "; ".join(problems or ["it reads back differently"]))
    os.chmod(tmp, os.stat(path).st_mode & 0o777)
    os.replace(tmp, path)
    print(f"signed {path}: {len(before)} bytes, now {len(after)}; {r['n'].bit_length()}-bit key, "
          f"certificate \"{r['subject']}\", image digest {DIGESTS[r['digest_oid']]} {r['embedded'].hex()}")


def check(path):
    problems, r = signature_problems(open(path, "rb").read())
    if r:
        print(f"{path}: signature of {r['size']} bytes at {r['table']}; signer \"{r['subject']}\" "
              f"({r['n'].bit_length()}-bit RSA{', self-signed' if r['self_signed'] else ''}); "
              f"image digest {DIGESTS[r['digest_oid']]} {r['embedded'].hex()}")
    for p in problems:
        print(f"{path}: {p}")
    if problems:
        sys.exit(1)
    print(f"{path}: the signature is whole, its digests match and its RSA signatures verify")


def main(argv):
    if len(argv) == 4 and argv[1] == "sign":
        sign(argv[2], argv[3])
    elif len(argv) == 3 and argv[1] == "check":
        check(argv[2])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv)
