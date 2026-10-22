"""Bounded timing facts, independent of venue, feed cadence and transport."""


class CheckpointTimingError(ValueError):
    def __init__(self,reason,*,phase,start_ns,observed_ns,previous_ns,limit_ns):
        super().__init__(reason)
        origin=start_ns if previous_ns is None else previous_ns
        interval=observed_ns-origin
        self.diagnostic=dict(schema='STARK_CHECKPOINT_TIMING_FAILURE_V1',phase=phase,
            window_start_ns=start_ns,observed_ns=observed_ns,previous_checkpoint_ns=previous_ns,
            measured_interval_ns=interval,permitted_interval_ns=limit_ns,
            deviation_ns=interval-limit_ns,strict_order_violation=previous_ns is not None and interval<=0)


def checkpoint_failures(error):
    """Only known numeric facts; no arbitrary exception attributes or full traces."""
    pending=[error];rows=[];visited=0
    while pending and len(rows)<8 and visited<32:
        item=pending.pop();visited+=1
        if isinstance(item,CheckpointTimingError):rows.append(dict(item.diagnostic))
        elif isinstance(item,BaseExceptionGroup):pending.extend(reversed(item.exceptions[:8]))
    return rows
