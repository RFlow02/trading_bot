"""PROTOTYPE (proto/journal-dictionary): opt-in compressed journal payloads, container 7.

Container 7 is the multi-epoch container 4 with every record payload stored as a zlib stream
against one fixed, versioned dictionary. Nothing above the storage changes: every reader
receives the same canonical payload text as from container 4, and validation, hashes, the
seal, the replay and the certificates are computed on that text.

The dictionary is recoverable on its own: its exact bytes and SHA-256 are stored inside the
journal (table journal_codec), and the same immutable file, named by that digest, ships with the
code (journal_dictionaries/). Every read verifies the bytes against the stored digest before any
decompression; zlib then checks the dictionary identity (DICTID) and each stream's Adler-32.
The GENESIS is NOT changed: a container-7 session stores exactly the canonical records a
container-4 session would, so the halt seal (computed on that text) and the certificate are
identical, and they bind what the dictionary must decode to. The container version itself
(user_version 7) declares the storage.

Stored payload: one tag byte, then
  0x00  the canonical UTF-8 text (only for sequence 1, the GENESIS);
  0x01  a zlib stream with the dictionary (its DICTID and Adler-32 are checked by zlib).
Decoding refuses a wrong tag, a wrong or altered dictionary, a truncated or corrupted stream,
trailing bytes and any expansion beyond MAX_PAYLOAD_BYTES; the result must be canonical text.
Durability is unchanged: the same single INSERT in the same transaction, the same fsyncs.
"""
import hashlib
from pathlib import Path
import zlib

CODEC = "STARK_JOURNAL_ZLIB_DICT_V1"
COMPRESSED_EPOCH_SCHEMA_VERSION = 7
MAX_PAYLOAD_BYTES = 16 * 1024 * 1024
RAW, DEFLATE = 0, 1
LEVEL = 6
DICTIONARIES = Path(__file__).with_name("journal_dictionaries")
CODEC_TABLE = """CREATE TABLE journal_codec (
    codec TEXT PRIMARY KEY CHECK (codec = 'STARK_JOURNAL_ZLIB_DICT_V1'),
    dictionary_sha256 TEXT NOT NULL CHECK (typeof(dictionary_sha256) = 'text' AND length(dictionary_sha256) = 64),
    dictionary BLOB NOT NULL CHECK (typeof(dictionary) = 'blob' AND length(dictionary) BETWEEN 1 AND 32768)
)"""


class JournalCodecError(ValueError):
    """A stored payload or codec declaration that cannot be decoded exactly; always refused."""


def _require(condition, message):
    if not condition:
        raise JournalCodecError(message)


def dictionary_file(sha256):
    """The immutable dictionary shipped with the code, by digest (used to create journals)."""
    path = DICTIONARIES / f"{sha256}.zdict"
    data = path.read_bytes()
    _require(hashlib.sha256(data).hexdigest() == sha256, "shipped journal dictionary differs from its digest")
    return data


def declaration(dictionary):
    return dict(codec=CODEC, dictionary_sha256=hashlib.sha256(dictionary).hexdigest())


def encode(text, dictionary, *, sequence):
    """The stored bytes of one canonical payload (GENESIS raw, every later record compressed)."""
    data = text.encode("utf-8")
    if sequence == 1:
        return bytes([RAW]) + data
    compressor = zlib.compressobj(LEVEL, zlib.DEFLATED, 15, 9, zlib.Z_DEFAULT_STRATEGY, dictionary)
    return bytes([DEFLATE]) + compressor.compress(data) + compressor.flush()


def decode(stored, dictionary, *, sequence):
    """The canonical payload text of one stored payload; any deviation is refused."""
    _require(type(stored) is bytes and len(stored) >= 2, "stored payload is not a codec blob")
    tag, body = stored[0], stored[1:]
    if sequence == 1:
        _require(tag == RAW, "the GENESIS payload must be stored uncompressed")
        _require(len(body) <= MAX_PAYLOAD_BYTES, "stored payload exceeds the decoded size bound")
        data = body
    else:
        _require(tag == DEFLATE, "a record payload must be compressed with the journal dictionary")
        try:
            decompressor = zlib.decompressobj(15, dictionary)
            data = decompressor.decompress(body, MAX_PAYLOAD_BYTES + 1)
        except zlib.error as error:
            raise JournalCodecError(f"corrupted payload or wrong dictionary: {error}") from error
        _require(len(data) <= MAX_PAYLOAD_BYTES and not decompressor.unconsumed_tail,
                 "stored payload exceeds the decoded size bound")
        _require(decompressor.eof and not decompressor.unused_data, "truncated payload or trailing bytes")
    try:
        return data.decode("utf-8")
    except UnicodeError as error:
        raise JournalCodecError("decoded payload is not UTF-8") from error


def load(connection):
    """The verified dictionary of a container-7 journal (None for any other container).

    The single codec row must name this codec and its bytes must match its stored digest.
    """
    if connection.execute("PRAGMA user_version").fetchone()[0] != COMPRESSED_EPOCH_SCHEMA_VERSION:
        return None
    rows = connection.execute("SELECT codec, dictionary_sha256, dictionary FROM journal_codec").fetchall()
    _require(len(rows) == 1, "a compressed journal has exactly one codec row")
    codec, sha256, dictionary = rows[0]
    _require(codec == CODEC and type(dictionary) is bytes and hashlib.sha256(dictionary).hexdigest() == sha256,
             "journal dictionary differs from its digest")
    return dictionary


def decoded_row(row, dictionary):
    """A journal_records row with its payload as canonical text (identity for other containers)."""
    if dictionary is None:
        return row
    return (*row[:5], decode(row[5], dictionary, sequence=row[0]), row[6])
