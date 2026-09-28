from oms.oms_files.order_models import (
    OrderState,
    OrderStatus,
)

class OrderStore:
    def __init__(self) -> None:
        self.orders_by_client_id: dict[str, OrderState] = {}
        self.client_id_by_exchange_id: dict[str, str] = {}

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
            self.client_id_by_exchange_id[order.exchange_order_id] = order.client_order_id

    def get_by_client_id(self, client_order_id: str,) -> OrderState | None:
        return self.orders_by_client_id.get(client_order_id)

    def get_by_exchange_id(self, exchange_order_id: str,) -> OrderState | None:
        client_order_id = (self.client_id_by_exchange_id.get(exchange_order_id))

        if client_order_id is None:
            return None

        return self.orders_by_client_id[client_order_id]

    def update(self, order: OrderState) -> None:
        if not isinstance(order, OrderState):
            raise ValueError("order must be OrderState")

        current_order = self.orders_by_client_id.get(order.client_order_id)

        if current_order is None:
            raise ValueError("client_order_id does not exist")

        old_exchange_id = current_order.exchange_order_id
        new_exchange_id = order.exchange_order_id

        if old_exchange_id is not None:
            if new_exchange_id != old_exchange_id:
                raise ValueError("exchange_order_id cannot change once assigned")
        elif new_exchange_id is not None:
            existing_client_id = (self.client_id_by_exchange_id.get(new_exchange_id))

            if (existing_client_id is not None and existing_client_id != order.client_order_id):
                raise ValueError("exchange_order_id already belongs to another order")

            self.client_id_by_exchange_id[new_exchange_id] = order.client_order_id

        self.orders_by_client_id[order.client_order_id] = order

    def active_orders(self, symbol: str) -> tuple[OrderState, ...]:
        if (type(symbol) is not str or not symbol or symbol != symbol.strip()):
            raise ValueError("symbol must be a non-empty string without surrounding whitespace")

        active_statuses = (OrderStatus.PENDING_NEW, OrderStatus.OPEN, OrderStatus.PARTIAL)

        orders = [order for order in self.orders_by_client_id.values() if(order.symbol == symbol and order.status in active_statuses)]

        return tuple(sorted(orders, key=lambda order : order.client_order_id,))

    def rejected_since(self, symbol: str, since_ms: int) -> tuple[OrderState, ...]:
        """REJECTED orders for symbol whose rejection was processed at or after since_ms (local clock)."""
        if type(since_ms) is not int:
            raise ValueError("since_ms must be an integer")

        orders = [order for order in self.orders_by_client_id.values() if (order.symbol == symbol and order.status is OrderStatus.REJECTED and order.updated_at_ms >= since_ms)]

        return tuple(sorted(orders, key=lambda order: order.client_order_id,))
