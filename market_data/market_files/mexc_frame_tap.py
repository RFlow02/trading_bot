"""A public binary tap on the same pinned Client that feeds ValidatedMexc."""
from market_data.market_files.book_integrity import FaultKind
from market_data.market_files.mexc_feed_evidence import (
    FeedEvidenceError, MexcFrameBuffer, sample_receive_clock,
)
from market_data.market_files.validated_mexc import ValidatedMexc


class FrameTapMexc(ValidatedMexc):
    """Opt-in evidence only; baseline decoding and the single book remain owned.

    The hook runs after Client's frame dispatch/JSON sniff but before MEXC's
    protobuf decode. WebSocket transport framing/compression is handled below
    this boundary; the payload here is the original protobuf message bytes.
    """
    def __init__(self, config=None, *, supervisor=None, frame_buffer, clock_sampler=sample_receive_clock):
        if not isinstance(frame_buffer, MexcFrameBuffer) or frame_buffer.provenance != "CCXT_SHARED_CLIENT":
            raise FeedEvidenceError("shared-client evidence buffer required")
        super().__init__(config, supervisor=supervisor)
        self.frame_buffer, self.clock_sampler = frame_buffer, clock_sampler
        self._capture_client = None
        self._capture_connection = None

    def handle_message(self, client, message):
        if self._intentional_close:
            return  # The receive window ended; no late mutation of the book.
        try:
            clock = self.clock_sampler()  # Before validation, decoding and book work.
            if self.is_binary_message(message):
                if self._intentional_close or client is not self.book_supervisor.current_client:
                    raise FeedEvidenceError("UNOWNED_OR_RETIRED_CLIENT")
                if not self._context_transport_healthy or not self.book_supervisor.transport_healthy:
                    raise FeedEvidenceError("TRANSPORT_ALREADY_INVALID")
                if any(getattr(client, name, False) for name in ("gunzip", "inflate", "decompressBinary")):
                    raise FeedEvidenceError("PROTOBUF_PAYLOAD_TRANSFORM_ENABLED")
                if self._capture_client is not None and client is not self._capture_client:
                    raise FeedEvidenceError("CAPTURE_CLIENT_CHANGED")
                connection = getattr(client, "connection", None)
                if connection is None or (self._capture_connection is not None and connection is not self._capture_connection):
                    raise FeedEvidenceError("CAPTURE_PHYSICAL_CONNECTION_CHANGED_OR_ABSENT")
                self._capture_client = client
                self._capture_connection = connection
                self.frame_buffer.capture(message, transport_generation=self.book_supervisor.transport_generation,
                                          clock=clock)
        except Exception as error:
            self.frame_buffer.failure = self.frame_buffer.failure or str(error)
            self._context_transport_healthy = False
            self.book_supervisor.invalidate(None, FaultKind.TRANSPORT, "FRAME_TAP_FAILED: " + str(error))
            raise
        return super().handle_message(client, message)

    def on_error(self, client, error):
        if not self._intentional_close and client is self.book_supervisor.current_client:
            self.frame_buffer.failure = self.frame_buffer.failure or "OBSERVED_TRANSPORT_ERROR"
        return super().on_error(client, error)

    def on_close(self, client, error):
        if not self._intentional_close and client is self.book_supervisor.current_client:
            self.frame_buffer.failure = self.frame_buffer.failure or "OBSERVED_TRANSPORT_CLOSE"
        return super().on_close(client, error)
