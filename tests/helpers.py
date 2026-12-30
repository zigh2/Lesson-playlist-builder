import random
from pathlib import Path

from library_scanner import Material, SeriesInfo


def make_series(num, n=None, durs=None, rnd=None):
    """سلسلة وهمية: n مادة بمدد من durs (دورياً) أو عشوائية."""
    rnd = rnd or random
    if durs is not None and n is None:
        n = len(durs)
    mats = []
    for i in range(n):
        d = durs[i % len(durs)] if durs else rnd.choice([1200, 1700, 2400, 3300, 4000, 5400, 7000])
        mats.append(Material(i + 1, Path(f"/x/{num}/{i + 1}.mp3"), 1000, d))
    return SeriesInfo(f"{num:03d}" if isinstance(num, int) else str(num), f"سلسلة{num}", Path(f"/x/{num}"), "Le", mats)
