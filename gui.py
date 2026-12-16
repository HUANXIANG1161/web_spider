import logging
import queue
import threading
import tkinter as tk
from tkinter import ttk

import storage
from step3_crawl import DEFAULT_SEED, crawl, setup_logging


STRATEGY_LABELS = {
    "BFS（广度优先）": "bfs",
    "DFS（深度优先）": "dfs",
    "大站优先（Priority）": "priority",
}


class QueueHandler(logging.Handler):
    """把 logging 记录送进 GUI 的消息队列。"""

    def __init__(self, msg_queue):
        super().__init__()
        self.msg_queue = msg_queue

    def emit(self, record):
        self.msg_queue.put(("log", self.format(record)))


class SpiderApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("论文爬虫")
        self.geometry("1100x780")
        self.minsize(900, 620)

        self.max_pages_var = tk.IntVar(value=4)
        self.strategy_var = tk.StringVar(value="BFS（广度优先）")
        self.download_pdf_var = tk.BooleanVar(value=False)
        self.status_var = tk.StringVar(value="就绪")

        self.msg_queue = queue.Queue()
        self.stop_event = threading.Event()
        self.worker = None
        self._closing = False

        self._build_ui()

        setup_logging()
        self.queue_handler = QueueHandler(self.msg_queue)
        self.queue_handler.setFormatter(
            logging.Formatter(
                "%(asctime)s [%(levelname)s] %(message)s",
                "%H:%M:%S",
            )
        )
        logging.getLogger().addHandler(self.queue_handler)

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self):
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=3)
        self.rowconfigure(3, weight=1)

        # 顶部控制区：第一行参数，第二行动作
        top = ttk.Frame(self, padding=10)
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(1, weight=1)

        ttk.Label(top, text="种子 URL（每行一个）：").grid(
            row=0, column=0, sticky="nw"
        )
        self.seed_text = tk.Text(top, height=2, width=60, wrap="none")
        self.seed_text.insert("1.0", DEFAULT_SEED)
        self.seed_text.grid(
            row=0, column=1, sticky="ew", padx=(0, 10)
        )

        ttk.Label(top, text="最多页数：").grid(
            row=0, column=2, sticky="w"
        )
        ttk.Spinbox(
            top, from_=1, to=20,
            textvariable=self.max_pages_var, width=5,
        ).grid(row=0, column=3, sticky="w", padx=(0, 10))

        ttk.Label(top, text="策略：").grid(
            row=0, column=4, sticky="w"
        )
        self.strategy_box = ttk.Combobox(
            top,
            textvariable=self.strategy_var,
            values=list(STRATEGY_LABELS),
            state="readonly",
            width=18,
        )
        self.strategy_box.grid(row=0, column=5, sticky="w")

        actions = ttk.Frame(top)
        actions.grid(
            row=1, column=0, columnspan=6, sticky="ew", pady=(8, 0)
        )

        ttk.Label(
            top,
            text="提示：大站优先建议填 2 个以上不同站点；每行一个 URL",
            foreground="#666666",
        ).grid(row=2, column=0, columnspan=6, sticky="w", pady=(4, 0))

        ttk.Checkbutton(
            actions, text="下载 PDF", variable=self.download_pdf_var
        ).pack(side="left")

        self.start_btn = ttk.Button(
            actions, text="开始爬取", command=self.start_crawl
        )
        self.start_btn.pack(side="left", padx=(10, 0))

        self.stop_btn = ttk.Button(
            actions, text="停止", command=self.stop_crawl,
            state="disabled",
        )
        self.stop_btn.pack(side="left", padx=5)

        # 状态区
        status = ttk.Frame(self, padding=(10, 0, 10, 8))
        status.grid(row=1, column=0, sticky="ew")
        ttk.Label(
            status, textvariable=self.status_var
        ).pack(side="left")

        # 结果表
        tree_frame = ttk.Frame(self, padding=(10, 0))
        tree_frame.grid(row=2, column=0, sticky="nsew")
        tree_frame.rowconfigure(0, weight=1)
        tree_frame.columnconfigure(0, weight=1)

        columns = ("title", "authors", "date", "pdf", "url")
        headings = {
            "title": "标题",
            "authors": "作者",
            "date": "发表时间",
            "pdf": "PDF",
            "url": "URL",
        }
        widths = {
            "title": 340,
            "authors": 240,
            "date": 100,
            "pdf": 80,
            "url": 300,
        }

        self.tree = ttk.Treeview(
            tree_frame, columns=columns, show="headings"
        )
        for col in columns:
            self.tree.heading(col, text=headings[col])
            self.tree.column(col, width=widths[col], anchor="w")
        self.tree.grid(row=0, column=0, sticky="nsew")

        vsb = ttk.Scrollbar(
            tree_frame, orient="vertical", command=self.tree.yview
        )
        vsb.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=vsb.set)

        hsb = ttk.Scrollbar(
            tree_frame, orient="horizontal", command=self.tree.xview
        )
        hsb.grid(row=1, column=0, sticky="ew")
        self.tree.configure(xscrollcommand=hsb.set)

        # 日志区
        log_frame = ttk.LabelFrame(self, text="运行日志", padding=5)
        log_frame.grid(
            row=3, column=0, sticky="nsew",
            padx=10, pady=(8, 10),
        )
        log_frame.rowconfigure(0, weight=1)
        log_frame.columnconfigure(0, weight=1)

        self.log_text = tk.Text(
            log_frame, height=8, wrap="word", state="disabled"
        )
        self.log_text.grid(row=0, column=0, sticky="nsew")

        log_vsb = ttk.Scrollbar(
            log_frame, orient="vertical",
            command=self.log_text.yview,
        )
        log_vsb.grid(row=0, column=1, sticky="ns")
        self.log_text.configure(yscrollcommand=log_vsb.set)

    def log(self, message: str):
        self.log_text.configure(state="normal")
        self.log_text.insert("end", message + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _read_seeds(self) -> list[str]:
        text = self.seed_text.get("1.0", "end").strip()
        seeds = []
        for line in text.splitlines():
            for part in line.replace(",", " ").split():
                url = part.strip()
                if url and url not in seeds:
                    seeds.append(url)
        return seeds

    def start_crawl(self):
        seeds = self._read_seeds()
        if not seeds:
            self.log("请输入至少一个种子 URL")
            return

        invalid = [
            seed for seed in seeds
            if not seed.startswith(("http://", "https://"))
        ]
        if invalid:
            self.log(
                f"种子 URL 必须以 http:// 或 https:// 开头：{invalid[0]}"
            )
            return

        try:
            max_pages = int(self.max_pages_var.get())
        except (tk.TclError, ValueError):
            self.log("最多页数必须是整数")
            return

        if max_pages < 1:
            self.log("最多页数至少为 1")
            return

        self.tree.delete(*self.tree.get_children())
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

        self.stop_event.clear()
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.strategy_box.configure(state="disabled")
        self.seed_text.configure(state="disabled")
        self.status_var.set("爬取中...")

        strategy = STRATEGY_LABELS.get(self.strategy_var.get(), "bfs")
        self.log(
            f"策略：{self.strategy_var.get()}，"
            f"种子 {len(seeds)} 个，最多 {max_pages} 页"
        )
        for seed in seeds:
            self.log(f"  - {seed}")
        if strategy == "priority" and len(seeds) < 2:
            self.log("提示：只有 1 个站点时，大站优先会退化为页面类型/深度排序")

        self.worker = threading.Thread(
            target=self._worker,
            args=(
                seeds,
                max_pages,
                bool(self.download_pdf_var.get()),
                strategy,
            ),
            daemon=True,
        )
        self.worker.start()
        self.after(100, self._poll_queue)

    def _worker(self, seeds, max_pages, download_pdf, strategy):
        try:
            papers = crawl(
                seeds,
                max_pages=max_pages,
                stop_event=self.stop_event,
                on_paper=lambda p: self.msg_queue.put(("paper", p)),
                strategy=strategy,
                download_pdf=download_pdf,
            )

            conn = storage.get_connection()
            try:
                storage.init_db(conn)
                inserted, skipped = storage.save_papers(conn, papers)
                csv_count = storage.export_csv(conn)
            finally:
                if conn is not None:
                    conn.close()

            self.msg_queue.put(
                ("done", (papers, inserted, skipped, csv_count))
            )
        except Exception as exc:
            logging.getLogger(__name__).exception("爬虫异常")
            self.msg_queue.put(("error", str(exc)))

    def _poll_queue(self):
        if self._closing:
            return

        try:
            while True:
                kind, payload = self.msg_queue.get_nowait()

                if kind == "log":
                    self.log(payload)
                elif kind == "paper":
                    self._add_paper(payload)
                elif kind == "done":
                    self._on_done(*payload)
                    return
                elif kind == "error":
                    self.worker = None
                    self.status_var.set("出错")
                    self.log(f"错误：{payload}")
                    self._finish()
                    return
        except queue.Empty:
            pass

        if self.worker is not None and self.worker.is_alive():
            self.after(100, self._poll_queue)

    def _add_paper(self, paper):
        authors = ", ".join(paper["authors"])
        pdf_text = "已下载" if paper.get("pdf_path") else ""
        self.tree.insert(
            "", "end",
            values=(
                paper["title"],
                authors,
                paper["publish_date"],
                pdf_text,
                paper["url"],
            ),
        )

    def _on_done(self, papers, inserted, skipped, csv_count):
        self.worker = None
        pdf_count = sum(1 for p in papers if p.get("pdf_path"))
        state = "已停止" if self.stop_event.is_set() else "完成"
        self.status_var.set(
            f"{state}，共 {len(papers)} 篇，PDF {pdf_count} 个"
        )
        self.log(
            f"{state}：论文 {len(papers)} 篇，"
            f"PDF {pdf_count} 个，"
            f"入库新增 {inserted} 篇，重复 {skipped} 篇，"
            f"CSV 共 {csv_count} 篇"
        )
        self._finish()

    def stop_crawl(self):
        self.stop_event.set()
        self.stop_btn.configure(state="disabled")
        self.status_var.set("正在停止...")

    def _finish(self):
        self.start_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self.strategy_box.configure(state="readonly")
        self.seed_text.configure(state="normal")

    def _on_close(self):
        self._closing = True
        self.stop_event.set()
        self.destroy()


if __name__ == "__main__":
    app = SpiderApp()
    app.mainloop()
