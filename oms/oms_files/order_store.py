from oms.oms_files.order_models import (
    OrderState,
    OrderStatus,
)
from oms.oms_files.observed_containers import ObservedDict


_ACTIVE_STATUSES = (
    OrderStatus.PENDING_NEW,
    OrderStatus.OPEN,
    OrderStatus.PARTIAL,
)
_MISSING = object()


class OrderStore:
    """Authoritative order history plus operational indexes (G2).

    orders_by_client_id keeps every order ever stored. The active and REJECTED
    indexes follow every mutation of that mapping (including direct item
    assignment); any entry they cannot classify exactly, or a replaced mapping,
    disables them and queries fall back to the original full scans.
    Index and change-tracking state lives in slots: it is derived observation,
    not owner state, so vars(store) still shows only the two mappings.
    """

    __slots__ = ("_active_ids", "_rejected_ids", "_indexed", "_faulty_keys", "_changed_orders",
                 "_changed_exchange_ids", "_observed_orders", "_observed_exchange_ids", "__dict__", "__weakref__")

    def __init__(self) -> None:
        self._active_ids: dict[str, set[str]] = {}
        self._rejected_ids: dict[str, set[str]] = {}
        self._indexed: dict[str, tuple[str, str]] = {}
        self._faulty_keys: set = set()
        self._changed_orders: set = set()
        self._changed_exchange_ids: set = set()
        self._observed_orders = ObservedDict(self._order_changed)
        self._observed_exchange_ids = ObservedDict(self._changed_exchange_ids.add)
        self.orders_by_client_id: dict[str, OrderState] = self._observed_orders
        self.client_id_by_exchange_id: dict[str, str] = self._observed_exchange_ids

    def _order_changed(self, key) -> None:
        self._changed_orders.add(key)
        previous = self._indexed.pop(key, None)
        if previous is not None:
            symbol, bucket = previous
            (self._active_ids if bucket == "ACTIVE" else self._rejected_ids)[symbol].discard(key)
        self._faulty_keys.discard(key)
        order = self._observed_orders.get(key, _MISSING)
        if order is _MISSING:
            return
        try:
            exact = (type(order) is OrderState and order.client_order_id == key
                     and type(order.symbol) is str and isinstance(order.status, OrderStatus))
        except Exception:
            exact = False
        if not exact:
            self._faulty_keys.add(key)
            return
        if order.status in _ACTIVE_STATUSES:
            bucket, index = "ACTIVE", self._active_ids
        elif order.status is OrderStatus.REJECTED:
            bucket, index = "REJECTED", self._rejected_ids
        else:
            return
        index.setdefault(order.symbol, set()).add(key)
        self._indexed[key] = (order.symbol, bucket)

    @property
    def index_usable(self) -> bool:
        """True while both mappings are the observed originals with exact entries."""
        return (not self._faulty_keys and self.orders_by_client_id is self._observed_orders
                and self.client_id_by_exchange_id is self._observed_exchange_ids)

    @property
    def tracking_intact(self) -> bool:
        """True while both mappings are the observed originals, so every
        mutation made through them was recorded by drain_changed_keys()."""
        return (self.orders_by_client_id is self._observed_orders
                and self.client_id_by_exchange_id is self._observed_exchange_ids)

    def drain_changed_keys(self) -> tuple[frozenset, frozenset]:
        """Keys of both mappings mutated since the previous call (single consumer)."""
        orders, exchange_ids = frozenset(self._changed_orders), frozenset(self._changed_exchange_ids)
        self._changed_orders.clear()
        self._changed_exchange_ids.clear()
        return orders, exchange_ids

    def add(self, order: OrderState) -> None:
        if not isinstance(order, OrderState):
            raise ValueError("order must be OrderState")

        if order.client_order_id in self.orders_by_client_id:
            raise ValueError("client_order_id already exists")

        if order.exchange_order_id is not None:
            if order.exchange_order_id in self.client_id_by_exchange_id:
                raise ValueError("exchange_order_id already exists")

        self.orders_by_client_id[order.client_order_id] = order

        if order.exchange_order_id is not None:
            self.client_id_by_exchange_id[order.exchange_order_id] = (
                order.client_order_id
            )

    def evict(self, client_order_id: str) -> OrderState:
        """Long-run v4: physically forget a retired order whose history is durable.

        Both mappings are updated through their observed containers, so change
        tracking reports the key. A rehydration reinstates it with add().
        """
        order = self.orders_by_client_id[client_order_id]
        if order.exchange_order_id is not None and self.client_id_by_exchange_id.get(order.exchange_order_id) == client_order_id:
            del self.client_id_by_exchange_id[order.exchange_order_id]
        del self.orders_by_client_id[client_order_id]
        return order

    def get_by_client_id(
        self,
        client_order_id: str,
    ) -> OrderState | None:
        return self.orders_by_client_id.get(client_order_id)

    def get_by_exchange_id(
        self,
        exchange_order_id: str,
    ) -> OrderState | None:
        client_order_id = self.client_id_by_exchange_id.get(exchange_order_id)

        if client_order_id is None:
            return None

        return self.orders_by_client_id[client_order_id]

    def update(self, order: OrderState) -> None:
        """Store a forward snapshot, preserving order terms and both clock domains.

        Equal local timestamps are allowed. Callers must use the latest snapshot;
        timestamps alone cannot distinguish conflicting updates in one millisecond.
        All checks precede mutation of either index.
        """
        if not isinstance(order, OrderState):
            raise ValueError("order must be OrderState")

        current_order = self.orders_by_client_id.get(order.client_order_id)

        if current_order is None:
            raise ValueError("client_order_id does not exist")

        for field in ("symbol", "side", "price", "original_quantity", "created_at_ms"):
            if getattr(order, field) != getattr(current_order, field):
                raise ValueError(f"{field} cannot change for an existing order")

        if order.updated_at_ms < current_order.updated_at_ms:
            raise ValueError("updated_at_ms cannot move backwards")
        if order.filled_quantity < current_order.filled_quantity:
            raise ValueError("filled_quantity cannot decrease")
        if current_order.last_exchange_event_ms is not None and (
            order.last_exchange_event_ms is None
            or order.last_exchange_event_ms < current_order.last_exchange_event_ms
        ):
            raise ValueError(
                "last_exchange_event_ms cannot move backwards or be cleared"
            )

        # Snapshot guards, not a replacement for the event-driven state machine.
        # A fill before ACK can move PENDING_NEW directly to PARTIAL or FILLED.
        if current_order.status in (OrderStatus.FILLED, OrderStatus.REJECTED):
            if order.status is not current_order.status:
                raise ValueError("final order status cannot change")
        if current_order.status is OrderStatus.CANCELLED:
            if order.status not in (OrderStatus.CANCELLED, OrderStatus.FILLED):
                raise ValueError("CANCELLED can only remain CANCELLED or become FILLED")
        if current_order.status is not OrderStatus.PENDING_NEW:
            if (
                order.status in (OrderStatus.PENDING_NEW, OrderStatus.REJECTED)
                and order.status is not current_order.status
            ):
                raise ValueError("accepted orders cannot return to pending or rejected")

        old_exchange_id = current_order.exchange_order_id
        new_exchange_id = order.exchange_order_id

        if old_exchange_id is not None:
            if new_exchange_id != old_exchange_id:
                raise ValueError("exchange_order_id cannot change once assigned")
        elif new_exchange_id is not None:
            existing_client_id = self.client_id_by_exchange_id.get(new_exchange_id)

            if (
                existing_client_id is not None
                and existing_client_id != order.client_order_id
            ):
                raise ValueError("exchange_order_id already belongs to another order")

            self.client_id_by_exchange_id[new_exchange_id] = order.client_order_id

        self.orders_by_client_id[order.client_order_id] = order

    def active_orders(self, symbol: str) -> tuple[OrderState, ...]:
        if type(symbol) is not str or not symbol or symbol != symbol.strip():
            raise ValueError(
                "symbol must be a non-empty string without surrounding whitespace"
            )

        if self.index_usable:
            orders = [self._observed_orders[key] for key in self._active_ids.get(symbol, ())]
        else:
            orders = [
                order
                for order in self.orders_by_client_id.values()
                if (order.symbol == symbol and order.status in _ACTIVE_STATUSES)
            ]

        return tuple(
            sorted(
                orders,
                key=lambda order: order.client_order_id,
            )
        )

    def rejected_since(self, symbol: str, since_ms: int) -> tuple[OrderState, ...]:
        """REJECTED orders for symbol whose rejection was processed at or after since_ms (local clock)."""
        if type(since_ms) is not int:
            raise ValueError("since_ms must be an integer")

        candidates = None
        if self.index_usable:
            try:
                candidates = [self._observed_orders[key] for key in self._rejected_ids.get(symbol, ())]
            except TypeError:  # unhashable symbol: the original scan decides
                candidates = None
        if candidates is None:
            candidates = [
                order
                for order in self.orders_by_client_id.values()
                if order.symbol == symbol and order.status is OrderStatus.REJECTED
            ]
        orders = [order for order in candidates if order.updated_at_ms >= since_ms]

        return tuple(
            sorted(
                orders,
                key=lambda order: order.client_order_id,
            )
        )
