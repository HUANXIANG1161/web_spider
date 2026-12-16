import argparse
import logging
import os
import re
import time
from collections import Counter
from urllib.parse import urljoin, urlsplit, urlunsplit, urlparse

from bs4 import BeautifulSoup
import requests
import storage
from fetcher import fetch_html
from frontier import domain_of, dynamic_site_score, make_frontier
from pdf_downloader import download_pdf as download_pdf_file
from robots_policy import RobotsPolicy
from step2_parse import parse_paper

logger = logging.getLogger(__name__)


def setup_logging() -> None:
    os.makedirs("logs", exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler("logs/crawl.log", encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )



DEFAULT_SEED = "https://arxiv.org/list/cs.CL/2017-06"

# ACL Anthology 论文页形如 /2023.acl-long.1/。
ACL_PAPER_RE = re.compile(r"/\d{4}\.[a-z0-9-]+\.\d+/?$", re.IGNORECASE)
ARXIV_VERSION_RE = re.compile(r"(/abs/.+?)v\d+$")

# 通用站点的导航/附件链接，避免把列表页、登录页当论文抓。
NAV_SEGMENTS = (
    "/about", "/login", "/search", "/help", "/tag", "/category",
    "/list", "/browse", "/static", "/api", "/people", "/faq",
    "/info", "/volumes", "/venues", "/posts",
)
ASSET_SUFFIXES = (
    ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp",
    ".zip", ".gz", ".tar", ".mp4", ".mp3", ".css", ".js",
)


def normalize_url(url: str) -> str:
    """Remove fragments, lowercase host, and drop a trailing slash."""
    url = url.strip()
    if not url:
        return ""
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https"):
        return ""
    host = (parts.hostname or "").lower()
    if not host:
        return ""
    try:
        port = parts.port
    except ValueError:
        return ""
    netloc = host
    if port is not None and not (
        (scheme == "http" and port == 80)
        or (scheme == "https" and port == 443)
    ):
        netloc = f"{host}:{port}"
    path = parts.path or "/"
    if path != "/":
        path = path.rstrip("/")
    if host == "arxiv.org" or host.endswith(".arxiv.org"):
        path = ARXIV_VERSION_RE.sub(r"\1", path)
    query = parts.query
    if (
        (host == "arxiv.org" or host.endswith(".arxiv.org"))
        and path.startswith("/abs/")
    ):
        query = ""
    return urlunsplit((scheme, netloc, path, query, ""))


def normalize_seeds(seeds: str | list[str] | tuple[str, ...]) -> list[str]:
    """Accept one URL or a list/tuple; strip, deduplicate, validate."""
    raw = [seeds] if isinstance(seeds, str) else list(seeds)
    result = []
    for item in raw:
        text = item.strip()
        if not text:
            continue
        url = normalize_url(text)
        if not url:
            raise ValueError(f"无效种子 URL: {text!r}")
        if url not in result:
            result.append(url)
    if not result:
        raise ValueError("至少需要一个种子 URL")
    return result


def is_paper_url(url: str) -> bool:
    """Heuristic: arXiv/ACL 有明确规则；其他站点要求路径带数字。"""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    path = parsed.path or "/"

    if host == "arxiv.org" or host.endswith(".arxiv.org"):
        return "/abs/" in path

    if host == "aclanthology.org" or host.endswith(".aclanthology.org"):
        return bool(ACL_PAPER_RE.search(path))

    lowered = path.lower()
    if lowered in ("", "/"):
        return False
    if lowered.endswith(ASSET_SUFFIXES):
        return False
    if any(segment in lowered for segment in NAV_SEGMENTS):
        return False
    return any(ch.isdigit() for ch in path)


def extract_links(
    html: str,
    base_url: str,
    allowed_hosts: set[str] | None = None,
) -> list[str]:
    soup = BeautifulSoup(html, "lxml")
    links = []
    for a in soup.select("a[href]"):
        href = a.get("href")
        if not href:
            continue
        full = normalize_url(urljoin(base_url, href))
        if not full:
            continue
        parsed = urlparse(full)
        if parsed.scheme not in ("http", "https"):
            continue
        host = (parsed.hostname or "").lower()
        if allowed_hosts is not None and host not in allowed_hosts:
            continue
        if is_paper_url(full):
            links.append(full)
    return links


def crawl(
    seeds: str | list[str] | tuple[str, ...],
    max_pages: int = 4,
    stop_event=None,
    on_paper=None,
    strategy: str = "bfs",
    download_pdf: bool = False,
) -> list[dict]:
    seeds = normalize_seeds(seeds)
    allowed_hosts = {
        (urlparse(seed).hostname or "").lower() for seed in seeds
    }
    domain_seen: Counter[str] = Counter()
    for seed in seeds:
        domain_seen[domain_of(seed)] += 1

    attempted = 0        # 真正发起请求的页数（受 max_pages 限制）
    fetched = 0          # 下载成功的页数
    fetch_failed = 0     # 重试后仍抓取失败的页数
    parse_failed = 0     # 下载成功但解析失败的页数
    skipped = 0          # robots 拒绝的 URL 数
    pdf_ok = 0
    pdf_failed = 0
    pdf_skipped = 0

    site_score_fn = lambda url: dynamic_site_score(url, domain_seen)
    frontier = make_frontier(strategy, site_score_fn=site_score_fn)
    seen = set(seeds)
    for seed in seeds:
        frontier.push(seed, 0, is_seed=True)
    papers = []
    policy = RobotsPolicy("CourseSpider")

    logger.info(
        f"种子 {len(seeds)} 个，允许站点："
        f"{', '.join(sorted(allowed_hosts))}"
    )
    for seed in seeds:
        host = urlparse(seed).hostname or "?"
        logger.info(f"robots delay {host}: {policy.crawl_delay(seed)}")

    while frontier and attempted < max_pages:
        if stop_event is not None and stop_event.is_set():
            logger.info("收到停止请求，结束爬取")
            break

        url, depth = frontier.pop()

        if not policy.can_fetch(url):
            logger.warning(f"robots disallow: {url}")
            skipped += 1
            continue

        delay = policy.crawl_delay(url)
        if attempted > 0:
            if stop_event is not None:
                if stop_event.wait(delay):
                    logger.info("收到停止请求，结束爬取")
                    break
            else:
                time.sleep(delay)

        attempted += 1
        logger.info(f"[{attempted}/{max_pages}] {url}")

        try:
            html = fetch_html(url, max_attempts=3, retry_delay=delay)
        except requests.RequestException as exc:
            logger.error(f"抓取失败，跳过：{url} -> {exc}")
            fetch_failed += 1
            continue

        fetched += 1

        if is_paper_url(url):
            try:
                paper = parse_paper(html, url)
            except Exception:
                logger.exception(f"解析失败，跳过：{url}")
                parse_failed += 1
                continue

            paper["pdf_path"] = ""
            if download_pdf and paper.get("pdf_url"):
                pdf_url = paper["pdf_url"]
                if not policy.can_fetch(pdf_url):
                    logger.warning(f"PDF robots disallow: {pdf_url}")
                    pdf_skipped += 1
                else:
                    pdf_delay = policy.crawl_delay(pdf_url)
                    should_download = True
                    if stop_event is not None:
                        if stop_event.wait(pdf_delay):
                            logger.info("收到停止请求，跳过 PDF 下载")
                            pdf_skipped += 1
                            should_download = False
                    else:
                        time.sleep(pdf_delay)

                    if should_download:
                        try:
                            logger.info(f"  下载 PDF: {pdf_url}")
                            path = download_pdf_file(pdf_url)
                            paper["pdf_path"] = str(path)
                            pdf_ok += 1
                            logger.info(f"  PDF: {path.name}")
                        except Exception as exc:
                            pdf_failed += 1
                            logger.warning(
                                f"PDF 下载失败，跳过：{pdf_url} -> {exc}"
                            )

            papers.append(paper)
            logger.info(f"  标题: {paper['title']}")

            if on_paper is not None:
                on_paper(paper)

        for link in extract_links(html, url, allowed_hosts):
            if link not in seen:
                seen.add(link)
                domain_seen[domain_of(link)] += 1
                frontier.push(link, depth + 1)

    logger.info(
        f"完成：尝试 {attempted} 页，下载成功 {fetched} 页，"
        f"抓取失败 {fetch_failed} 页，解析失败 {parse_failed} 页，"
        f"robots 跳过 {skipped} 个，PDF 成功 {pdf_ok} 个，"
        f"PDF 失败 {pdf_failed} 个，PDF 跳过 {pdf_skipped} 个，"
        f"论文 {len(papers)} 篇"
    )

    return papers


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--strategy",
        choices=["bfs", "dfs", "priority"],
        default="bfs",
    )
    parser.add_argument("--max-pages", type=int, default=4)
    parser.add_argument(
        "--seed",
        action="append",
        dest="seeds",
        metavar="URL",
        help="种子 URL，可重复；默认 arXiv 列表页",
    )
    parser.add_argument("--download-pdf", action="store_true")
    args = parser.parse_args()

    setup_logging()
    seeds = args.seeds or [DEFAULT_SEED]
    papers = crawl(
        seeds,
        max_pages=args.max_pages,
        strategy=args.strategy,
        download_pdf=args.download_pdf,
    )
    logger.info(f"共抓到 {len(papers)} 篇论文")

    conn = storage.get_connection()
    storage.init_db(conn)
    inserted, skipped = storage.save_papers(conn, papers)
    logger.info(f"入库：新增 {inserted} 篇，重复跳过 {skipped} 篇")
    count = storage.export_csv(conn)
    logger.info(f"导出 CSV：{count} 篇 -> {storage.CSV_PATH}")
    conn.close()


if __name__ == "__main__":
    main()