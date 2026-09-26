import math


def calculate_flow_imbalance(buy_volume, sell_volume):
    for value in (buy_volume, sell_volume):
        if type(value) not in (int, float):
            raise ValueError("value must be a int or float number")
        if not math.isfinite(value):
            raise ValueError("value must be finite")
        if value < 0: 
            raise ValueError("value must be nonnegative")
        
    if buy_volume == 0 and sell_volume == 0:
        return None

    return (buy_volume - sell_volume) / (buy_volume + sell_volume)

def calculate_order_book_imbalance(bid_depth, ask_depth):
    for value in (bid_depth, ask_depth):
        if type(value) not in (int, float):
            raise ValueError("value must be a int or float number")
        if not math.isfinite(value):
            raise ValueError("value must be finite")
        if value < 0: 
            raise ValueError("value must be nonnegative")   

    if bid_depth == 0 and ask_depth == 0:
        return None

    return (bid_depth - ask_depth) / (bid_depth + ask_depth)