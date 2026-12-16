from collections import deque
from collections.abc import Callable
import heapq
import itertools
import math
from urllib.parse import urlparse


DEFAULT_SITE_COUNT = 0
SEED_BOOST = 1_000_000_000


def domain_of(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def dynamic_site_score(url: str, domain_seen: dict[str, int]) -> int:
    """用已发现的 URL 数量近似站点规模，映射到 0-100。

    1 个 -> 6，10 个 -> 21，100 个 -> 40，1000 个 -> 60。
    这是“大站优先”的启发式定义；数量越大，站点得分越高。
    """
    count = domain_seen.get(domain_of(url), DEFAULT_SITE_COUNT)
    return min(100, round(20 * math.log10(1 + count)))


def page_type_bonus(url: str) -> int:
    if "/list/" in url:
        return 30
    if "/abs/" in url:
        return 20
    if "/pdf/" in url or url.lower().endswith(".pdf"):
        return 10
    return 0


def priority_score(
    url: str,
    depth: int = 0,
    site_score_fn: Callable[[str], int] | None = None,
) -> int:
    site = site_score_fn(url) if site_score_fn is not None else 0
    return site * 1000 + page_type_bonus(url) * 10 - depth * 5


class BFSFrontier:
    def __init__(self):
        self._q = deque()

    def push(self, url: str, depth: int = 0, is_seed: bool = False):
        self._q.append((url, depth))

    def pop(self) -> tuple[str, int]:
        return self._q.popleft()

    def __bool__(self) -> bool:
        return bool(self._q)


class DFSFrontier:
    def __init__(self):
        self._q = []

    def push(self, url: str, depth: int = 0, is_seed: bool = False):
        self._q.append((url, depth))

    def pop(self) -> tuple[str, int]:
        return self._q.pop()

    def __bool__(self) -> bool:
        return bool(self._q)


class PriorityFrontier:
    """按动态站点规模、页面类型、深度取下一个 URL。

    种子页统一加一个很高的临时优先级，保证填写的每个种子站点
    都先被访问一次；之后才按站点规模严格排序。
    """

    def __init__(self, site_score_fn: Callable[[str], int] | None = None):
        self._heap = []
        self._seq = itertools.count()
        self._site_score_fn = site_score_fn or (lambda url: 0)

    def push(self, url: str, depth: int = 0, is_seed: bool = False):
        score = priority_score(url, depth, self._site_score_fn)
        if is_seed:
            score += SEED_BOOST
        heapq.heappush(self._heap, (-score, next(self._seq), url, depth))

    def pop(self) -> tuple[str, int]:
        _, _, url, depth = heapq.heappop(self._heap)
        return url, depth

    def __bool__(self) -> bool:
        return bool(self._heap)


def make_frontier(
    strategy: str,
    site_score_fn: Callable[[str], int] | None = None,
):
    if strategy == "bfs":
        return BFSFrontier()
    if strategy == "dfs":
        return DFSFrontier()
    if strategy == "priority":
        return PriorityFrontier(site_score_fn)
    raise ValueError(f"未知策略: {strategy!r}")
