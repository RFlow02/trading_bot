"""PROTOTYPE: mutation matrix of the container-7 journal codec (same engine and rules as the MEC matrix).

Usage: python -B -s -m research.ER05_LONG_RUN_BOUNDED_MEMORY.lr_journal_codec_mutations --checkout DIR --output DIR
"""
import sys

from research.ER05_LONG_RUN_BOUNDED_MEMORY import lr_d_lr_10_mutations as engine

T = "recovery.recovery_tests.test_journal_codec"
CODEC, DJ, SEAL = ("recovery/recovery_files/journal_codec.py", "recovery/recovery_files/durable_journal.py",
                   "recovery/recovery_files/journal_seal.py")

MUTATIONS = [
    dict(id="J01", invariant="a stream must end exactly (no truncation, no trailing bytes)",
         sites=[(CODEC, '        _require(decompressor.eof and not decompressor.unused_data, "truncated payload or trailing bytes")\n', "")],
         tests=[T + ".CodecTests.test_every_malformed_payload_is_refused"]),
    dict(id="J02", invariant="only the GENESIS is stored raw; every later record is compressed",
         sites=[(CODEC, '        _require(tag == DEFLATE, "a record payload must be compressed with the journal dictionary")\n', "")],
         tests=[T + ".CodecTests.test_every_malformed_payload_is_refused"]),
    dict(id="J03", invariant="decompression never expands beyond the bound",
         sites=[(CODEC, "        _require(len(data) <= MAX_PAYLOAD_BYTES and not decompressor.unconsumed_tail,",
                        "        _require(True,")],
         tests=[T + ".CodecTests.test_expansion_beyond_the_bound_is_refused"]),
    dict(id="J04", invariant="the dictionary digest is verified before any decompression",
         sites=[(CODEC, "    _require(codec == CODEC and type(dictionary) is bytes and hashlib.sha256(dictionary).hexdigest() == sha256,",
                        "    _require(codec == CODEC and type(dictionary) is bytes,")],
         tests=[T + ".JournalTests.test_an_altered_payload_or_dictionary_is_refused_by_every_reader"]),
    dict(id="J05", invariant="the seal is computed on the decoded canonical text",
         sites=[(SEAL, "        for record in decoded_records(connection, rows):  # container 7: the canonical text, as every reader sees it\n"
                       "            digest.record(record_row(record))",
                       "        for row in rows:\n            digest.record(row)")],
         tests=[T + ".SessionEquivalenceTests.test_records_seal_and_certificate_are_identical"]),
    dict(id="J06", invariant="the GENESIS is stored raw (readable without the dictionary)",
         sites=[(CODEC, "    if sequence == 1:\n        return bytes([RAW]) + data\n", "")],
         tests=[T + ".JournalTests.test_reopen_append_and_read"]),
    dict(id="J07", invariant="every streamed record is decoded and validated",
         sites=[(DJ, "                record = JournalRecord(*journal_codec.decoded_row(row, dictionary))\n"
                     "                if type(record.sequence) is not int or record.sequence <= previous:",
                     "                record = JournalRecord(*row)\n"
                     "                if type(record.sequence) is not int or record.sequence <= previous:")],
         tests=[T + ".SessionEquivalenceTests.test_records_seal_and_certificate_are_identical"]),
    dict(id="J08", invariant="a decoded payload must be valid UTF-8 canonical text",
         sites=[(CODEC, '        return data.decode("utf-8")', '        return data.decode("latin-1")')],
         tests=[T + ".JournalTests.test_an_altered_payload_or_dictionary_is_refused_by_every_reader"]),
]

if __name__ == "__main__":
    engine.MUTATIONS[:] = MUTATIONS
    sys.exit(engine.main())
