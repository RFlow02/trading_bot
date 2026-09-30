from paper_execution.paper_files.book_state import PaperBookState, BookLevelUpdate


def test_book_state_tracks_latest_quantity():
    book = PaperBookState()

    first = BookLevelUpdate(symbol="BTC/USDT", side="BID", price=100.0, displayed_quantity=5.0, exchange_timestamp_ms=1000)
    second = BookLevelUpdate(symbol="BTC/USDT", side="BID", price=100.0, displayed_quantity=3.0, exchange_timestamp_ms=1020)

    book.apply_update(first)
    assert book.get_level("BTC/USDT", "BID", 100.0).displayed_quantity == 5.0

    book.apply_update(second)
    assert book.get_level("BTC/USDT", "BID", 100.0).displayed_quantity == 3.0

    assert book.get_level("BTC/USDT", "ASK", 100.0) is None