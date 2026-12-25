"""Run independent reads at the same time."""

from concurrent.futures import ThreadPoolExecutor


def together(*calls):
    """Run independent reads at the same time and return their results in order.

    One policy read makes about twenty AWS calls. One after another, all of them outlast the 30 seconds
    in which an observation counts as fresh.
    """
    if not calls:
        return []
    with ThreadPoolExecutor(max_workers=min(len(calls), 16)) as pool:
        return [future.result() for future in [pool.submit(call) for call in calls]]
