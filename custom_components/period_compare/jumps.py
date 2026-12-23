"""Find changes of a counter which cannot be real.

Some devices lose their total and get it back later, for example an inverter with an
error in its firmware. The statistics then contain the whole total as the change of a
single hour, and every period with this hour would be wrong.
"""

from collections.abc import Iterable
from heapq import nlargest

HOUR = 3600.0

# A jump is at least this many times larger than every normal hour.
_FACTOR = 20
# So many normal hours are necessary to know what is normal.
_NORMAL_HOURS = 24
# With more of them than this, it is not an error but the way the device works.
_MOST = 20


def find_jumps(
    hours: Iterable[tuple[float, float]], limit: float
) -> dict[float, float]:
    """Return start and change of all hours which cannot be real.

    The limit is more than any house needs in one hour. After a gap in the data, the
    first hour contains everything since then, so what counts is the change per hour.
    """
    rates = []
    previous = None
    for start, change in hours:
        # Nobody knows how long the first change took.
        if previous is not None and abs(change) > 1e-6:
            passed = max(1.0, (start - previous) / HOUR)
            rates.append((abs(change) / passed, start, change))
        previous = start
    largest = nlargest(_MOST + 1, rates)
    for count in range(min(_MOST, len(rates) - _NORMAL_HOURS), 0, -1):
        smallest, normal = largest[count - 1][0], largest[count][0]
        if smallest > max(limit, _FACTOR * normal):
            return dict(sorted((start, change) for _, start, change in largest[:count]))
    return {}
