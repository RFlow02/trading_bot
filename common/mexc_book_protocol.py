"""Tail-based protocol helpers shared with the validated research candidate."""


def patched_cache_index(exchange, orderbook, cache):
    nonce = exchange.safe_integer(orderbook, 'nonce')
    first = exchange.safe_value(cache, 0)
    first_head = exchange.safe_integer_n(first, ['r', 'version', 'fromVersion'])
    if nonce is None or first_head is None or nonce < first_head - 1:
        return -1
    for index, delta in enumerate(cache):
        tail = exchange.safe_integer_n(delta, ['toVersion', 'version', 'r'])
        if tail is not None and tail > nonce:
            return index
    return len(cache)


def apply_tail_delta(exchange, orderbook, delta):
    previous = exchange.safe_integer(orderbook, 'nonce')
    tail = exchange.safe_integer_n(delta, ['toVersion', 'version', 'r'])
    if tail is not None and previous is not None and tail <= previous:
        return False
    orderbook['nonce'] = tail
    exchange.handle_bookside_delta(orderbook['asks'], exchange.safe_list(delta, 'asks', []))
    exchange.handle_bookside_delta(orderbook['bids'], exchange.safe_list(delta, 'bids', []))
    return True
