BASE, PER_ITEM = 4.0, 1.5


def predict(item_count):
    return round(BASE + PER_ITEM * item_count)
