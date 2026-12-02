from collections import deque
import heapq
import itertools
from urllib.parse import urlparse

SITE_WEIGHTS = {
    "arxiv.org": 100,
    # 以后加站点时在这里补，例如：
    # "pubmed.ncbi.nlm.nih.gov": 90,
    # "aclanthology.org": 80,
}
DEFAULT_WEIGHT = 10


def site_weight(url: str) -> int:
    host = (urlparse(url).hostname or "").lower()
    best_weight = DEFAULT_WEIGHT
    best_len = -1
    for domain, weight in SITE_WEIGHTS.items():
        if host == domain or host.endswith("." + domain):
            if len(domain) > best_len:
                best_weight = weight
                best_len = len(domain)
    return best_weight


def page_type_bonus(url: str) -> int:
    if "/list/" in url:
        return 30
    if "/abs/" in url:
        return 20
    if "/pdf/" in url:
        return 10
    return 0


def priority_score(url: str, depth: int = 0) -> int:
    return site_weight(url) * 1000 + page_type_bonus(url) * 10 - depth * 5


class BFSFrontier:
    def __init__(self):
        self._q = deque()

    def push(self, url: str, depth: int = 0):
        self._q.append((url, depth))

    def pop(self) -> tuple[str, int]:
        return self._q.popleft()

    def __bool__(self) -> bool:
        return bool(self._q)


class DFSFrontier:
    def __init__(self):
        self._q = []

    def push(self, url: str, depth: int = 0):
        self._q.append((url, depth))

    def pop(self) -> tuple[str, int]:
        return self._q.pop()

    def __bool__(self) -> bool:
        return bool(self._q)


class PriorityFrontier:
    """按站点权重/页面类型/深度取下一个 URL。"""

    def __init__(self):
        self._heap = []
        self._seq = itertools.count()

    def push(self, url: str, depth: int = 0):
        score = priority_score(url, depth)
        heapq.heappush(self._heap, (-score, next(self._seq), url, depth))

    def pop(self) -> tuple[str, int]:
        _, _, url, depth = heapq.heappop(self._heap)
        return url, depth

    def __bool__(self) -> bool:
        return bool(self._heap)


def make_frontier(strategy: str):
    if strategy == "bfs":
        return BFSFrontier()
    if strategy == "dfs":
        return DFSFrontier()
    if strategy == "priority":
        return PriorityFrontier()
    raise ValueError(f"未知策略: {strategy!r}")