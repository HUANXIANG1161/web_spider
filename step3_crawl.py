import time
from urllib.parse import urljoin

import argparse
import logging
import os
import storage

from bs4 import BeautifulSoup
import requests
from fetcher import fetch_html
from frontier import make_frontier
from pdf_downloader import download_pdf as download_pdf_file

from step2_parse import parse_paper

from robots_policy import RobotsPolicy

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



def extract_links(html: str, base_url: str) -> list[str]:
    soup = BeautifulSoup(html, "lxml")
    links = []
    for a in soup.select("a[href]"):
        href = a.get("href")
        full = urljoin(base_url, href)
        if full.startswith("https://arxiv.org/abs/"):
            links.append(full)
    return links


def crawl(
    seed: str,
    max_pages: int = 4,
    stop_event=None,
    on_paper=None,
    strategy: str = "bfs",
    download_pdf: bool = False,
) -> list[dict]:
    attempted = 0        # 真正发起请求的页数（受 max_pages 限制）
    fetched = 0          # 下载成功的页数
    fetch_failed = 0     # 重试后仍抓取失败的页数
    parse_failed = 0     # 下载成功但解析失败的页数
    skipped = 0          # robots 拒绝的 URL 数
    pdf_ok = 0
    pdf_failed = 0
    pdf_skipped = 0

    frontier = make_frontier(strategy)
    frontier.push(seed, 0)
    seen = {seed}
    papers = []
    policy = RobotsPolicy("CourseSpider")

    # 第一次会下载 robots.txt，并打印 arXiv 的 15 秒
    logger.info(f"robots delay: {policy.crawl_delay(seed)}")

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

        if "/abs/" in url:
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

        for link in extract_links(html, url):
            if link not in seen:
                seen.add(link)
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
    parser.add_argument("--download-pdf", action="store_true")
    args = parser.parse_args()

    setup_logging()
    seed = "https://arxiv.org/list/cs.CL/2017-06"
    papers = crawl(
        seed,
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