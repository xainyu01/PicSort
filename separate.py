#!/usr/bin/env python3
"""
separate_raw_jpg.py - 将文件夹中的 RAW (ARW/DNG) 和 JPG 文件分开存放

用法:
    python separate_raw_jpg.py [目标目录] [--raw-dir RAW_DIR] [--jpg-dir JPG_DIR]

如果没有指定目标目录，则使用当前工作目录。
"""

import os
import sys
import shutil
import argparse
from pathlib import Path

def move_file(src: Path, dest_dir: Path, dry_run: bool = False) -> bool:
    """
    将文件移动到目标目录，自动处理重名冲突（添加数字后缀）。

    参数:
        src: 源文件路径
        dest_dir: 目标目录路径
        dry_run: 若为 True，仅打印操作而不实际移动

    返回:
        是否成功执行（或模拟执行）了移动操作
    """
    if not src.is_file():
        return False

    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = dest_dir / src.name

    # 处理重名冲突
    if dest_path.exists():
        stem = src.stem
        suffix = src.suffix
        counter = 1
        while dest_path.exists():
            new_name = f"{stem}_{counter}{suffix}"
            dest_path = dest_dir / new_name
            counter += 1

    if dry_run:
        print(f"[模拟] 将 '{src}' 移动到 '{dest_path}'")
    else:
        shutil.move(str(src), str(dest_path))
        print(f"移动: '{src}' -> '{dest_path}'")

    return True

def main():
    parser = argparse.ArgumentParser(
        description="将文件夹中的 RAW (ARW/DNG) 和 JPG 文件分别移动到不同子文件夹"
    )
    parser.add_argument(
        "directory", nargs="?", default=".",
        help="要处理的文件夹路径（默认为当前目录）"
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
        help="只模拟操作，不实际移动文件"
    )
    args = parser.parse_args()

    source_dir = Path(args.directory).resolve()
    if not source_dir.is_dir():
        print(f"错误: '{source_dir}' 不是一个有效的目录", file=sys.stderr)
        sys.exit(1)

    raw_dir = source_dir / args.raw_dir
    jpg_dir = source_dir / args.jpg_dir

    raw_extensions = {'.arw', '.dng'}
    jpg_extensions = {'.jpg', '.jpeg'}

    raw_moved = 0
    jpg_moved = 0
    skipped = 0

    print(f"处理目录: {source_dir}")
    if args.dry_run:
        print("---- 模拟模式（不会实际移动文件） ----")

    # 遍历文件夹中的文件（不递归子目录）
    for item in source_dir.iterdir():
        if not item.is_file():
            continue

        ext = item.suffix.lower()
        if ext in raw_extensions:
            if move_file(item, raw_dir, args.dry_run):
                raw_moved += 1
        elif ext in jpg_extensions:
            if move_file(item, jpg_dir, args.dry_run):
                jpg_moved += 1
        else:
            skipped += 1

    # 打印统计信息
    print("\n---- 完成 ----")
    print(f"移动 RAW 文件: {raw_moved} 个")
    print(f"移动 JPG 文件: {jpg_moved} 个")
    print(f"跳过（非目标格式）: {skipped} 个")
    if not args.dry_run:
        print(f"RAW 文件存放于: {raw_dir}")
        print(f"JPG 文件存放于: {jpg_dir}")

if __name__ == "__main__":
    main()