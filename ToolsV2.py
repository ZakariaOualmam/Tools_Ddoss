#!/usr/bin/env python3
import argparse
import asyncio
import random
import string
import urllib.parse
import os
from collections import defaultdict
from datetime import datetime
from typing import Dict

import aiohttp
from aiohttp import ClientSession, TCPConnector, ClientTimeout

try:
    import colorama
    from colorama import Fore, Style
    colorama.init()
    _HAS_COLOR = True
except Exception:
    _HAS_COLOR = False
    class Dummy:
        def __getattr__(self, name): return ""
    Fore = Style = Dummy()

# ---------- Configuration helpers ----------
USER_AGENTS = [
    # (shortened list; keep yours or extend)
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/115.0",
    "Googlebot/2.1 (+http://www.google.com/bot.html)",
    "Baiduspider ( http://www.baidu.com/search/spider.htm)",
    "curl/7.68.0",
    "python-requests/2.28.1",
]

METHODS = ["GET", "POST", "PUT", "HEAD"]
METHOD_WEIGHTS = [0.5, 0.25, 0.15, 0.1]


def random_ip() -> str:
    return ".".join(str(random.randint(1, 254)) for _ in range(4))


def generate_random_query() -> Dict[str, str]:
    return {
        k: ''.join(random.choices(string.ascii_lowercase + string.digits,
                                  k=random.randint(5, 12)))
        for k in ["q", "session", "token", "filter", "sort"]
    }


def generate_random_path() -> str:
    return random.choice([
        "/", "/index.php", "/wp-admin/admin-ajax.php",
        f"/api/{random.choice(['v1', 'v2'])}/data",
        f"/page/{random.randint(1, 10000)}",
        f"/{''.join(random.choices(string.ascii_letters, k=10))}"
    ])


def generate_random_payload() -> Dict:
    return {
        "data": ''.join(random.choices(string.ascii_letters + string.digits,
                                       k=random.randint(200, 600))),
        "meta": {
            "type": random.choice(["batch", "single"]),
            "signature": ''.join(random.choices(string.hexdigits.lower(), k=64)),
            "timestamp": datetime.utcnow().isoformat()
        }
    }


# ---------- Request logic ----------
async def make_request(session: ClientSession,
                       base_url: str,
                       stats: defaultdict,
                       timeout: float,
                       max_retries: int = 2) -> None:
    method = random.choices(METHODS, weights=METHOD_WEIGHTS, k=1)[0]
    path = generate_random_path()
    url = urllib.parse.urljoin(base_url, path)

    headers = {
        "User-Agent": random.choice(USER_AGENTS),
        "Accept": "*/*",
        "Cache-Control": "no-cache",
        "X-Forwarded-For": random_ip(),
        "X-Real-IP": random_ip(),
        "Content-Type": random.choice(["application/json", "application/x-www-form-urlencoded"])
    }

    attempt = 0
    backoff = 0.2
    while attempt <= max_retries:
        try:
            # Use ClientTimeout passed via session or per-request
            if method == "GET":
                async with session.get(url, headers=headers, params=generate_random_query(),
                                       timeout=ClientTimeout(total=timeout)) as resp:
                    stats[resp.status] += 1
                    return
            elif method == "POST":
                async with session.post(url, headers=headers, json=generate_random_payload(),
                                        timeout=ClientTimeout(total=timeout)) as resp:
                    stats[resp.status] += 1
                    return
            elif method == "PUT":
                async with session.put(url, headers=headers, json=generate_random_payload(),
                                       timeout=ClientTimeout(total=timeout)) as resp:
                    stats[resp.status] += 1
                    return
            elif method == "HEAD":
                async with session.head(url, headers=headers,
                                        timeout=ClientTimeout(total=timeout)) as resp:
                    stats[resp.status] += 1
                    return
        except asyncio.CancelledError:
            raise
        except (asyncio.TimeoutError, aiohttp.ClientError) as e:
            stats[type(e).__name__] += 1
            # small exponential backoff before retry
            await asyncio.sleep(backoff + random.random() * 0.1)
            backoff *= 2
            attempt += 1
        except Exception as e:
            stats[type(e).__name__] += 1
            return


# ---------- Worker & controller ----------
async def worker(name: int,
                 session: ClientSession,
                 base_url: str,
                 stats: defaultdict,
                 stop_event: asyncio.Event,
                 semaphore: asyncio.Semaphore,
                 timeout: float,
                 delay_between_requests: float):
    while not stop_event.is_set():
        async with semaphore:
            # spawn single request
            await make_request(session, base_url, stats, timeout)
        # small randomized delay to avoid hammering too uniformly
        await asyncio.sleep(delay_between_requests * (0.5 + random.random()))


async def stat_logger(stats: defaultdict, stop_event: asyncio.Event, interval: float = 2.0):
    while not stop_event.is_set():
        await asyncio.sleep(interval)
        snapshot = {k: v for k, v in stats.items()}
        status = " | ".join(f"{k}: {v}" for k, v in sorted(snapshot.items(), key=lambda x: str(x[0])))
        print(f"[{Fore.MAGENTA}STATS{Style.RESET_ALL}] {status}")


async def run_stress(target: str,
                     concurrency: int,
                     workers_count: int,
                     timeout: float,
                     duration: float,
                     delay_between_requests: float):
    stats = defaultdict(int)
    stop_event = asyncio.Event()

    connector = TCPConnector(limit=concurrency, ttl_dns_cache=300, force_close=False)
    # total timeout not set here: per-request ClientTimeout used
    async with aiohttp.ClientSession(connector=connector) as session:
        semaphore = asyncio.Semaphore(concurrency)
        # spawn workers
        tasks = []
        for i in range(workers_count):
            tasks.append(asyncio.create_task(worker(i, session, target, stats, stop_event, semaphore, timeout, delay_between_requests)))
        # logger
        tasks.append(asyncio.create_task(stat_logger(stats, stop_event)))
        print(f"[{Fore.GREEN if _HAS_COLOR else ''}STARTING{Style.RESET_ALL}] Target: {target} | concurrency: {concurrency} | workers: {workers_count}")
        try:
            # run for duration seconds (if duration <= 0 -> run until interrupted)
            if duration > 0:
                await asyncio.sleep(duration)
                stop_event.set()
            else:
                # run until Ctrl+C
                await asyncio.Event().wait()
        except asyncio.CancelledError:
            pass
        finally:
            stop_event.set()
            # cancel tasks gracefully
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            print(f"\n[{Fore.YELLOW if _HAS_COLOR else ''}STOPPED{Style.RESET_ALL}] Final stats:")
            for k, v in sorted(stats.items(), key=lambda x: (isinstance(x[0], int), x[0])):
                print(f"  {k}: {v}")


# ---------- CLI ----------
def parse_args():
    p = argparse.ArgumentParser(description="Async stress tester (use responsibly)")
    p.add_argument("target", help="Target URL (must start with http:// or https://)")
    p.add_argument("--concurrency", "-c", type=int, default=100, help="Max concurrent requests (default: 100)")
    p.add_argument("--workers", "-w", type=int, default=10, help="Number of worker tasks to spawn (default: 10)")
    p.add_argument("--timeout", "-t", type=float, default=3.0, help="Per-request timeout seconds (default: 3.0)")
    p.add_argument("--duration", "-d", type=float, default=0, help="Duration in seconds to run. 0 = run until interrupted (default: 0)")
    p.add_argument("--delay", type=float, default=0.01, help="Base delay between requests per worker in seconds (default: 0.01)")
    return p.parse_args()


def main():
    args = parse_args()
    if not args.target.startswith(("http://", "https://")):
        print(f"{Fore.RED if _HAS_COLOR else ''}ERROR: Target must start with http:// or https://{Style.RESET_ALL}")
        return

    loop = asyncio.get_event_loop()
    runner = run_stress(
        target=args.target,
        concurrency=args.concurrency,
        workers_count=args.workers,
        timeout=args.timeout,
        duration=args.duration,
        delay_between_requests=args.delay
    )

    try:
        loop.run_until_complete(runner)
    except KeyboardInterrupt:
        # nice graceful stop on Ctrl+C
        print(f"\n[{Fore.YELLOW if _HAS_COLOR else ''}STOPPING{Style.RESET_ALL}] Keyboard interrupt received. Shutting down...")
        for task in asyncio.all_tasks(loop):
            task.cancel()
        loop.run_until_complete(asyncio.sleep(0.1))
    finally:
        loop.close()


if __name__ == "__main__":
    main()
