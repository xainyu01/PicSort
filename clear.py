#!/usr/bin/env python3
"""
clean_orphan_raw.py - 删除 raw 文件夹中没有对应 JPG 文件的孤立 RAW (ARW/DNG) 文件

用法：
    python clean_orphan_raw.py [目标目录] [--raw-dir RAW_DIR] [--jpg-dir JPG_DIR] [--dry-run]
"""

import sys
import argparse
from pathlib import Path

def main():
    parser = argparse.ArgumentParser(
        description="删除 raw 文件夹中没有对应 JPG 文件的孤立 RAW (ARW/DNG) 文件"
    )
    parser.add_argument(
        "directory", nargs="?", default=".",
        help="要处理的文件夹路径（默认为当前目录），该目录下应包含 raw/ 和 jpg/ 子文件夹"
    )
    parser.add_argument(
        "--raw-dir", default="RAW",
        help="存放 RAW 文件的子文件夹名称（默认为 'RAW'）"
    )
    parser.add_argument(
        "--jpg-dir", default="JPG",
        help="存放 JPG 文件的子文件夹名称（默认为 'JPG'）"
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="只模拟操作，不实际删除文件"
    )
    args = parser.parse_args()

    source_dir = Path(args.directory).resolve()
    if not source_dir.is_dir():
        print(f"错误: '{source_dir}' 不是一个有效的目录", file=sys.stderr)
        sys.exit(1)

    raw_dir = source_dir / args.raw_dir
    jpg_dir = source_dir / args.jpg_dir

    if not raw_dir.exists():
        print(f"RAW 文件夹不存在: {raw_dir}")
        return
    if not jpg_dir.exists():
        print(f"JPG 文件夹不存在: {jpg_dir}，无法检查对应关系。")
        return

    raw_extensions = {'.arw', '.dng'}
    deleted_count = 0
    kept_count = 0

    # 收集 JPG 文件名（不含扩展名），用于快速匹配
    jpg_stems = set()
    for file in jpg_dir.iterdir():
        if file.is_file() and file.suffix.lower() in {'.jpg', '.jpeg'}:
            jpg_stems.add(file.stem.lower())  # 统一小写比较

    print(f"检查 RAW 文件夹: {raw_dir}")
    if args.dry_run:
        print("---- 模拟模式（不会实际删除文件） ----")

    for raw_file in raw_dir.iterdir():
        if not raw_file.is_file():
            continue
        if raw_file.suffix.lower() not in raw_extensions:
            continue

        stem = raw_file.stem.lower()
        if stem not in jpg_stems:
            # 没有对应的 JPG 文件，删除该 RAW
            if args.dry_run:
                print(f"[模拟] 将删除: {raw_file}")
            else:
                raw_file.unlink()
                print(f"删除: {raw_file}")
            deleted_count += 1
        else:
            kept_count += 1

    print("\n---- 清理完成 ----")
    print(f"保留的 RAW（有对应 JPG）: {kept_count} 个")
    print(f"删除的孤立 RAW: {deleted_count} 个")
    if args.dry_run:
        print("（模拟模式，未实际删除）")

if __name__ == "__main__":
    main()