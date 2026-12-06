"""OpenAI BrowseComp 本地按需抽题与解密工具（仅限本地评测，严禁将解密明文上传至公网）。

官方原仓：https://github.com/openai/simple-evals (browsecomp_eval.py)
数据源：https://openaipublic.blob.core.windows.net/simple-evals/browse_comp_test_set.csv (1,266 题)

用法（在本地终端运行）：
    python task_02_browsecomp_loader.py --count 5 --seed 42
"""

from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import io
import random
import urllib.request

CSV_URL = "https://openaipublic.blob.core.windows.net/simple-evals/browse_comp_test_set.csv"


def _derive_key(password: str, length: int) -> bytes:
    key = hashlib.sha256(password.encode("utf-8")).digest()
    return key * (length // len(key)) + key[: length % len(key)]


def _decrypt(ciphertext_b64: str, password: str) -> str:
    encrypted = base64.b64decode(ciphertext_b64)
    key = _derive_key(password, len(encrypted))
    return bytes(a ^ b for a, b in zip(encrypted, key)).decode("utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Sample & decrypt BrowseComp questions locally.")
    parser.add_argument("--count", type=int, default=3, help="Number of questions to sample (default: 3)")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for reproducible A/B testing")
    parser.add_argument("--show-answers", action="store_true", help="Print reference answers (keep hidden during blind run)")
    args = parser.parse_args()

    with urllib.request.urlopen(CSV_URL, timeout=30) as resp:
        text = resp.read().decode("utf-8")

    rows = list(csv.DictReader(io.StringIO(text)))
    rng = random.Random(args.seed)
    picked = rng.sample(rows, min(args.count, len(rows)))

    for idx, row in enumerate(picked, 1):
        canary = row.get("canary", "")
        question = _decrypt(row["problem"], canary)
        topic = row.get("problem_topic", "Unknown")
        print(f"=== BrowseComp Sample #{idx} [{topic}] ===")
        print(question)
        if args.show_answers:
            print(f"[Reference Answer]: {_decrypt(row['answer'], canary)}")
        print()


if __name__ == "__main__":
    main()
