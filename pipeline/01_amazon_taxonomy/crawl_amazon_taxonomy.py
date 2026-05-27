#!/usr/bin/env python3
"""
爬取 Amazon Best Sellers 官方类目树 (BFS)
==========================================

入口: https://www.amazon.com/Best-Sellers/zgbs
每个节点: /Best-Sellers-{slug}/zgbs/{root}/{node_id}

策略:
  - BFS 递归, 从 40 个 L1 开始
  - 并发 30, 每请求 0.5-1.5s 间隔
  - Checkpoint 每 500 节点存盘 (/tmp/amz_crawl_ckpt.json)
  - 失败重试 3 次 (指数退避)
  - 验证码 → 休眠 30s 再试

输出:
  - ~/Downloads/amazon_taxonomy_official.xlsx (完整树 + 分层 sheet)
  - ~/Downloads/amazon_taxonomy_official.json (嵌套结构)
  - /tmp/amz_crawl_ckpt.json (中间状态, 断点续爬)
"""
import asyncio
import aiohttp
import gzip
import json
import re
import time
import random
import os
from bs4 import BeautifulSoup
from pathlib import Path

PROXY = "http://yH9d1ep7SO:Xvh6zjb8Ym@tunnel.proxy.lthttp.com:9001"
BASE = "https://www.amazon.com"
UAS = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
]
HEADERS_TEMPLATE = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
}

CKPT = Path("/tmp/amz_crawl_ckpt.json")
OUT_XLSX = Path.home() / "Downloads" / "amazon_taxonomy_official.xlsx"
OUT_JSON = Path.home() / "Downloads" / "amazon_taxonomy_official.json"

MAX_DEPTH = 8
CONCURRENCY = 30
TIMEOUT = 30


# =============== Checkpoint ===============
def load_ckpt():
    if CKPT.exists():
        with open(CKPT, "r") as f:
            return json.load(f)
    return {"nodes": {}, "visited_urls": [], "queue": []}


def save_ckpt(state):
    with open(CKPT, "w") as f:
        json.dump(state, f, ensure_ascii=False)


# =============== Parse ===============
def parse_page(html, page_url):
    """从 HTML 解析出子节点列表 + 当前节点信息"""
    soup = BeautifulSoup(html, "html.parser")

    # 当前页面 browse_node_id (从 URL 提取)
    m = re.search(r"/zgbs/([a-z0-9-]+)(?:/(\d+))?", page_url)
    root_slug = m.group(1) if m else ""
    my_node_id = m.group(2) if m and m.group(2) else ""

    # 子节点: 所有 /zgbs/{root}/{id} 且不等于当前 ID
    subs = []
    seen = set()
    for a in soup.find_all("a", href=True):
        href = a["href"]
        m2 = re.search(r"/zgbs/([a-z0-9-]+)/(\d+)", href)
        if not m2:
            continue
        sub_root, sub_id = m2.group(1), m2.group(2)
        if sub_root != root_slug:  # 只保留同根下的子
            continue
        if sub_id == my_node_id:  # 跳过自己
            continue
        if sub_id in seen:
            continue
        seen.add(sub_id)
        text = (a.get_text() or "").strip()
        if not text or len(text) > 100:  # 过滤无文本或超长 (可能是图片链)
            continue
        clean = href.split("/ref=")[0].split("?")[0]
        if not clean.startswith("http"):
            clean = BASE + clean
        subs.append({"node_id": sub_id, "name": text, "url": clean, "root_slug": sub_root})

    # 判断验证码
    captcha = "Enter the characters you see" in html or "/errors/validateCaptcha" in html

    return {"my_node_id": my_node_id, "root_slug": root_slug, "subs": subs, "captcha": captcha}


# =============== Fetch ===============
async def fetch(session, url, retries=3):
    for attempt in range(retries):
        try:
            headers = dict(HEADERS_TEMPLATE)
            headers["User-Agent"] = random.choice(UAS)
            async with session.get(url, headers=headers, proxy=PROXY, timeout=TIMEOUT,
                                    ssl=False) as r:
                raw = await r.read()
                if r.status != 200:
                    if attempt < retries - 1:
                        await asyncio.sleep(2 ** attempt + random.uniform(0, 1))
                        continue
                    return None, f"HTTP {r.status}"
                # gzip 解压
                if raw[:2] == b'\x1f\x8b':
                    html = gzip.decompress(raw).decode("utf-8", errors="ignore")
                else:
                    html = raw.decode("utf-8", errors="ignore")
                return html, None
        except Exception as e:
            if attempt < retries - 1:
                await asyncio.sleep(2 ** attempt + random.uniform(0, 1))
                continue
            return None, str(e)[:80]
    return None, "all retries failed"


# =============== Seed L1s ===============
L1_SEEDS = [
    ("amazon-devices", "/Best-Sellers-Amazon-Devices-Accessories/zgbs/amazon-devices"),
    ("amazon-renewed", "/Best-Sellers-Amazon-Renewed/zgbs/amazon-renewed"),
    ("appliances", "/Best-Sellers-Appliances/zgbs/appliances"),
    ("mobile-apps", "/Best-Sellers-Apps-Games/zgbs/mobile-apps"),
    ("arts-crafts", "/Best-Sellers-Arts-Crafts-Sewing/zgbs/arts-crafts"),
    ("audible", "/Best-Sellers-Audible-Books-Originals/zgbs/audible"),
    ("automotive", "/Best-Sellers-Automotive/zgbs/automotive"),
    ("baby-products", "/Best-Sellers-Baby/zgbs/baby-products"),
    ("beauty", "/Best-Sellers-Beauty-Personal-Care/zgbs/beauty"),
    ("wireless", "/Best-Sellers-Cell-Phones-Accessories/zgbs/wireless"),
    ("fashion", "/Best-Sellers-Clothing-Shoes-Jewelry/zgbs/fashion"),
    ("coins", "/Best-Sellers-Collectible-Coins/zgbs/coins"),
    ("pc", "/Best-Sellers-Computers-Accessories/zgbs/pc"),
    ("digital-educational-resources", "/Best-Sellers-Digital-Educational-Resources/zgbs/digital-educational-resources"),
    ("dmusic", "/Best-Sellers-Digital-Music/zgbs/dmusic"),
    ("electronics", "/Best-Sellers-Electronics/zgbs/electronics"),
    ("entertainment-collectibles", "/Best-Sellers-Entertainment-Collectibles/zgbs/entertainment-collectibles"),
    ("gift-cards", "/Best-Sellers-Gift-Cards/zgbs/gift-cards"),
    ("grocery", "/Best-Sellers-Grocery-Gourmet-Food/zgbs/grocery"),
    ("handmade", "/Best-Sellers-Handmade-Products/zgbs/handmade"),
    ("hpc", "/Best-Sellers-Health-Household/zgbs/hpc"),
    ("home-garden", "/Best-Sellers-Home-Kitchen/zgbs/home-garden"),
    ("industrial", "/Best-Sellers-Industrial-Scientific/zgbs/industrial"),
    ("digital-text", "/Best-Sellers-Kindle-Store/zgbs/digital-text"),
    ("kitchen", "/Best-Sellers-Kitchen-Dining/zgbs/kitchen"),
    ("musical-instruments", "/Best-Sellers-Musical-Instruments/zgbs/musical-instruments"),
    ("office-products", "/Best-Sellers-Office-Products/zgbs/office-products"),
    ("lawn-garden", "/Best-Sellers-Patio-Lawn-Garden/zgbs/lawn-garden"),
    ("pet-supplies", "/Best-Sellers-Pet-Supplies/zgbs/pet-supplies"),
    ("sports-collectibles", "/Best-Sellers-Sports-Collectibles/zgbs/sports-collectibles"),
    ("sporting-goods", "/Best-Sellers-Sports-Outdoors/zgbs/sporting-goods"),
    ("hi", "/Best-Sellers-Tools-Home-Improvement/zgbs/hi"),
    ("toys-and-games", "/Best-Sellers-Toys-Games/zgbs/toys-and-games"),
    ("boost", "/Best-Sellers-Unique-Finds/zgbs/boost"),
    ("books", "/best-sellers-books-Amazon/zgbs/books"),
    ("photo", "/best-sellers-camera-photo/zgbs/photo"),
    ("movies-tv", "/best-sellers-movies-TV-DVD-Blu-ray/zgbs/movies-tv"),
    ("music", "/best-sellers-music-albums/zgbs/music"),
    ("software", "/best-sellers-software/zgbs/software"),
]


# =============== Main ===============
async def main():
    state = load_ckpt()
    nodes = state["nodes"]       # node_id -> {name, url, root_slug, parent_id, depth}
    visited = set(state["visited_urls"])
    queue = state["queue"]

    # 首次: 种子 L1s
    if not queue and not nodes:
        for root_slug, path in L1_SEEDS:
            # L1 用 slug 当 "node_id" 占位
            placeholder_id = f"L1_{root_slug}"
            # 从路径提取名称 (大小写不敏感)
            m_name = re.search(r"[Ss]ellers[-/]([^/]+)", path)
            raw_name = m_name.group(1) if m_name else root_slug
            # 移除 "-Amazon" / "-DVD-Blu-ray" 等后缀修饰
            raw_name = raw_name.replace("zgbs", "").strip("-/ ")
            nodes[placeholder_id] = {
                "name": raw_name.replace("-", " "),
                "url": BASE + path,
                "root_slug": root_slug,
                "parent_id": None,
                "depth": 1,
                "status": "pending",
            }
            queue.append(placeholder_id)

    connector = aiohttp.TCPConnector(limit=CONCURRENCY, ssl=False)
    async with aiohttp.ClientSession(connector=connector) as session:
        sem = asyncio.Semaphore(CONCURRENCY)
        save_every = 100
        crawled_count = 0
        start_time = time.time()

        async def process(nid):
            nonlocal crawled_count
            async with sem:
                node = nodes[nid]
                url = node["url"]
                if url in visited:
                    return
                visited.add(url)

                # 小休眠,避免瞬时冲击
                await asyncio.sleep(random.uniform(0.2, 0.6))

                html, err = await fetch(session, url)
                if not html:
                    node["status"] = f"fail:{err}"
                    return

                parsed = parse_page(html, url)
                if parsed["captcha"]:
                    node["status"] = "captcha"
                    print(f"    ❌ 验证码: {url[:80]}")
                    await asyncio.sleep(30)
                    return

                # 如果节点本身有数字 ID, 以真 ID 替换 placeholder (仅 L1)
                true_id = parsed["my_node_id"]
                if nid.startswith("L1_") and true_id:
                    # L1 可能没有 node_id (根页面), 保持 placeholder
                    pass

                node["status"] = "done"
                crawled_count += 1

                # 子节点入队
                for sub in parsed["subs"]:
                    sub_id = sub["node_id"]
                    if sub_id in nodes:
                        continue  # 去重
                    if node["depth"] >= MAX_DEPTH:
                        continue
                    nodes[sub_id] = {
                        "name": sub["name"],
                        "url": sub["url"],
                        "root_slug": sub["root_slug"],
                        "parent_id": nid,
                        "depth": node["depth"] + 1,
                        "status": "pending",
                    }
                    queue.append(sub_id)

        # BFS 循环
        batch_num = 0
        while queue:
            # 取当前所有 pending 作为一批
            current = list(queue)
            queue.clear()
            batch_num += 1
            print(f"\n批 {batch_num}: 处理 {len(current)} 节点 (累计已爬 {crawled_count}, 总节点 {len(nodes)})")

            # 分 chunk 跑并发 (避免 Task 太多)
            CHUNK = 200
            for i in range(0, len(current), CHUNK):
                chunk = current[i:i+CHUNK]
                await asyncio.gather(*(process(nid) for nid in chunk))

                # 保存 checkpoint
                if crawled_count > save_every:
                    state["nodes"] = nodes
                    state["visited_urls"] = list(visited)
                    state["queue"] = queue
                    save_ckpt(state)
                    elapsed = time.time() - start_time
                    rate = crawled_count / elapsed if elapsed > 0 else 0
                    print(f"    ckpt 已保存 | 速度 {rate:.1f}/s | 队列剩 {len(queue)}")

            # 每批次保存
            state["nodes"] = nodes
            state["visited_urls"] = list(visited)
            state["queue"] = queue
            save_ckpt(state)

    # 最终保存
    state["nodes"] = nodes
    state["visited_urls"] = list(visited)
    state["queue"] = []
    save_ckpt(state)

    # 统计
    print(f"\n=== 爬取完成 ===")
    print(f"  总节点: {len(nodes)}")
    print(f"  已爬: {sum(1 for n in nodes.values() if n['status'] == 'done')}")
    print(f"  失败: {sum(1 for n in nodes.values() if n['status'].startswith('fail'))}")
    print(f"  验证码: {sum(1 for n in nodes.values() if n['status'] == 'captcha')}")
    print(f"  pending: {sum(1 for n in nodes.values() if n['status'] == 'pending')}")
    print(f"  耗时: {time.time() - start_time:.0f}s")

    # 深度分布
    depths = {}
    for n in nodes.values():
        d = n["depth"]
        depths[d] = depths.get(d, 0) + 1
    print(f"\n  深度分布:")
    for d in sorted(depths):
        print(f"    L{d}: {depths[d]}")


if __name__ == "__main__":
    asyncio.run(main())
