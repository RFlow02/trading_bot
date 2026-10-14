"""Bounded native receipt reader. Manifest authentication is not a clock estimator."""
import base64
from collections import Counter, deque
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

from market_data.market_files.mexc_feed_evidence import ReceiveClock, MexcFrameReceipt
from market_data.market_files.mexc_d1_decoder import DESCRIPTOR_SHA256, SCHEMA_COMMIT
from market_data.market_files.validated_mexc import CCXT_VERSION, SOURCE_PINS, verify_installed_source
from research.ER05_E2A_TEMPORAL_ACQUISITION.capture import verify_bundle, SOURCE_FILES, sha256_file
from .native_decoder import NativeDecoder
from .markets import MarketUniverse, SourceLimits, SourceError

REPO = Path(__file__).resolve().parents[2]
MAX_LINE_BYTES = 16 * 1024 * 1024


def ndjson(path, cap=MAX_LINE_BYTES):
    with Path(path).open('rb') as stream:
        number = 0
        while line := stream.readline(cap + 1):
            number += 1
            if len(line) > cap or not line.endswith(b'\n'):
                raise SourceError(f'bounded NDJSON line rejected: {Path(path).name}:{number}')
            yield number, json.loads(line)


def verify_inputs(dataset, *, repo=REPO, limits=SourceLimits()):
    if type(limits) is not SourceLimits:
        raise SourceError('SourceLimits required')
    dataset = Path(dataset).resolve()
    if (dataset / 'manifest.json').stat().st_size > limits.max_metadata_bytes:
        raise SourceError('archive manifest resource cap')
    # Owner verifier streams every file, enforces exact file set and path containment.
    manifest = verify_bundle(dataset)
    for name in ('intent.json', 'config.json', 'market_metadata.json', 'reference_schema_manifest.json'):
        if (dataset / name).stat().st_size > limits.max_metadata_bytes:
            raise SourceError('archive metadata resource cap: ' + name)
    if (dataset / 'SUMMARY.json').exists() and (dataset / 'SUMMARY.json').stat().st_size > limits.max_metadata_bytes:
        raise SourceError('archive summary resource cap')
    verify_installed_source()
    intent = json.loads((dataset / 'intent.json').read_text(encoding='utf-8'))
    config = json.loads((dataset / 'config.json').read_text(encoding='utf-8'))
    schema = json.loads((dataset / 'reference_schema_manifest.json').read_text(encoding='utf-8'))
    metadata = json.loads((dataset / 'market_metadata.json').read_text(encoding='utf-8'))
    universe = MarketUniverse(config, metadata, limits=limits)
    if (intent['required_ccxt_version'] != CCXT_VERSION
            or intent['installed_versions']['ccxt'] != CCXT_VERSION
            or intent['required_installed_source_pins'] != SOURCE_PINS):
        raise SourceError('capture/installed CCXT pins differ')
    if set(intent['source_sha256']) != set(SOURCE_FILES):
        raise SourceError('capture repository source pin set differs')
    for name, expected in intent['source_sha256'].items():
        path = (Path(repo) / name).resolve()
        if not path.is_relative_to(Path(repo).resolve()) or sha256_file(path) != expected:
            raise SourceError('capture repository source pin differs: ' + name)
    if (schema['commit'] != SCHEMA_COMMIT or schema['descriptor_sha256'] != DESCRIPTOR_SHA256
            or sha256_file(dataset / 'reference_descriptor.pb') != DESCRIPTOR_SHA256):
        raise SourceError('capture schema pin differs')
    return dict(manifest_sha256=sha256_file(dataset / 'manifest.json'),
                files=manifest['files'], acquisition_head=intent['git_head'],
                source_sha256=intent['source_sha256'], ccxt_version=CCXT_VERSION,
                installed_source_pins=SOURCE_PINS, schema_commit=SCHEMA_COMMIT,
                descriptor_sha256=DESCRIPTOR_SHA256, symbols=list(universe.symbols))


@dataclass(frozen=True)
class NativeFrame:
    receipt: MexcFrameReceipt
    envelope: object
    prefix_sha256: str  # hash chain of original bytes, never substituted messages
    symbol: str
    symbol_sequence: int  # Observed local counter, NOT a venue trade sequence.

    @property
    def lineage_key(self):
        return self.symbol, self.receipt.source_id, self.receipt.transport_generation


class NativeSource:
    """Incremental callback order; no sorting by exchange time and no deduplication.

    A different source/transport is a terminal boundary. A fresh source and fresh
    owner are required for a new lineage. Envelope validation errors propagate.
    Constructor requires successful archive/source qualification; tests may call
    iter_frames directly with an explicit synthetic decoder and fixture.
    """
    def __init__(self, dataset, *, limits=SourceLimits()):
        self.dataset = Path(dataset).resolve()
        self.provenance = verify_inputs(self.dataset, limits=limits)
        config = json.loads((self.dataset / 'config.json').read_text(encoding='utf-8'))
        metadata = json.loads((self.dataset / 'market_metadata.json').read_text(encoding='utf-8'))
        self.universe = MarketUniverse(config, metadata, limits=limits)
        self.decoder = NativeDecoder(self.universe)

    def __iter__(self):
        return iter_frames(self.dataset / 'frames.ndjson', self.decoder)


def iter_frames(path, decoder):
    return NativeReader(path, decoder)


class NativeReader:
    """Peek only the local receive clock; qualify future content when consumed.

    AvailablePrefix can stop before decoding/validating a future payload. Invalid
    receive metadata itself cannot establish an ordered prefix and fails closed.
    """
    def __init__(self, path, decoder):
        self.rows = iter(ndjson(path, min(decoder.limits.max_frame_bytes * 2, decoder.universe.limits.max_line_bytes)))
        self.decoder = decoder
        self.pending = None
        self.previous = self.binding = None
        self.sequence = 0
        self.recent, self.counts = deque(), Counter()
        self.chain = bytes(32)
        self.failure = None
        self.symbol_sequences = Counter()

    def __iter__(self):
        return self

    def peek_receive_ns(self):
        if self.failure:
            raise SourceError(self.failure)
        try:
            if self.pending is None:
                self.pending = next(self.rows, None)
            if self.pending is None:
                return None
            return ReceiveClock(**self.pending[1]['receipt']['clock']).monotonic_after_ns
        except (ValueError, RuntimeError, KeyError, TypeError) as error:
            self.failure = str(error)
            raise

    def __next__(self):
        if self.peek_receive_ns() is None:
            raise StopIteration
        number, row = self.pending
        try:
            result = self._qualify(number, row)
        except (ValueError, RuntimeError, KeyError, TypeError) as error:
            self.failure = str(error)
            raise
        self.pending = None
        return result

    def _qualify(self, number, row):
        original = row['receipt']
        raw = base64.b64decode(row['frame_base64'], validate=True)
        clock = ReceiveClock(**original['clock'])
        receipt = MexcFrameReceipt(original['source_id'], original['provenance'],
            original['transport_generation'], original['sequence'], clock, raw)
        digest = hashlib.sha256(raw).hexdigest()
        current = (receipt.source_id, receipt.provenance, receipt.transport_generation)
        if (original['frame'] is not None or receipt.provenance != 'CCXT_SHARED_CLIENT'
                or receipt.sequence != self.sequence + 1 or digest != row['payload_sha256']):
            raise SourceError(f'raw binding, payload hash or sequence rejected at {number}')
        if self.binding is not None and current != self.binding:
            raise SourceError(f'new transport/source requires a new lineage at {number}')
        if self.previous and clock.monotonic_before_ns < self.previous.monotonic_after_ns:
            raise SourceError(f'local receipt regression at {number}')
        duplicate = self.counts[digest] > 0
        if type(row['duplicate_payload_within_last_1024']) is not bool or duplicate != row['duplicate_payload_within_last_1024']:
            raise SourceError(f'duplicate payload flag differs at {number}')
        self.recent.append(digest)
        self.counts[digest] += 1
        if len(self.recent) > 1024:
            old = self.recent.popleft()
            self.counts[old] -= 1
            if not self.counts[old]:
                del self.counts[old]
        decoded = self.decoder.decode(raw, receive_wall_ms=clock.wall_ms,
                                 receive_monotonic_ns=clock.monotonic_after_ns)
        # Length-delimited chain, including source lineage and exact receive evidence.
        identity = json.dumps(original, sort_keys=True, separators=(',', ':')).encode()
        self.chain = hashlib.sha256(self.chain + len(identity).to_bytes(8, 'big') + identity
                               + len(raw).to_bytes(8, 'big') + raw).digest()
        self.previous, self.binding, self.sequence = clock, current, receipt.sequence
        symbol = self.decoder.universe.resolve(decoded.symbol)
        self.symbol_sequences[symbol] += 1
        return NativeFrame(receipt, decoded, self.chain.hex(), symbol, self.symbol_sequences[symbol])
