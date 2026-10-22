"""Bounded producer queues: completion wakes the consumer without polling."""
import asyncio


async def drain_producer(queue, producer):
    """Drain every queued item, then propagate the producer's original outcome."""
    while True:
        if not queue.empty():
            yield queue.get_nowait()
            continue
        if producer.done():
            await producer
            return
        pending = asyncio.create_task(queue.get())
        try:
            await asyncio.wait((pending, producer), return_when=asyncio.FIRST_COMPLETED)
            if pending.done():
                yield pending.result()
        finally:
            if not pending.done():pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)
