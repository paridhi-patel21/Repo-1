"""
Convert raw keystroke events (key down / key up + millisecond timestamps)
into a fixed-length numeric feature vector:

    [dwell_1, dwell_2, ..., dwell_n, flight_1, flight_2, ..., flight_(n-1)]

  - Dwell time  = how long a single key is held down   (keyup - keydown)
  - Flight time = gap between releasing one key and pressing the next
                  (next keydown - previous keyup). Can be negative if the
                  typist starts pressing the next key before releasing the
                  current one (normal for fast typists) — this is fine and
                  informative, so we don't clip it.
"""


def events_to_features(events, expected_length):
    """
    events: list of {"key": str, "type": "down"|"up", "time": float(ms)}
    expected_length: number of characters in the password being typed

    Returns: (features: list[float] | None, error_message: str | None)
    """
    pending = []
    pairs = []

    for e in events:
        if e["type"] == "down":
            pending.append(e)
        elif e["type"] == "up" and pending:
            # FIFO match: the earliest still-open keydown gets this keyup
            d = pending.pop(0)
            pairs.append((d["time"], e["time"]))

    if len(pairs) != expected_length:
        return None, (
            f"Expected {expected_length} keystrokes, captured {len(pairs)}. "
            f"Please retype without using backspace or arrow keys."
        )

    pairs.sort(key=lambda p: p[0])  # order by keydown time
    dwell_times = [up - down for down, up in pairs]
    flight_times = [pairs[i][0] - pairs[i - 1][1] for i in range(1, len(pairs))]

    return dwell_times + flight_times, None
