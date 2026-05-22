import os
import re
import sys
import shutil
import sqlite3
import threading
import queue
import time
import string
from datetime import datetime, timedelta
from pathlib import Path
from collections import defaultdict
from tkinter import ttk, messagebox
import tkinter as tk

# ---------- 强制依赖检查 ----------
try:
    from PIL import Image
    from PIL.ExifTags import TAGS
except ImportError:
    root = tk.Tk()
    root.withdraw()
    messagebox.showerror(
        "缺少必要组件",
        "缺少必要组件 Pillow，无法读取照片拍摄时间。\n"
        "请使用命令 pip install Pillow 安装后重新启动程序。"
    )
    sys.exit(1)

try:
    import exifread
except ImportError:
    root = tk.Tk()
    root.withdraw()
    messagebox.showerror(
        "缺少必要组件",
        "缺少必要组件 exifread，无法读取 RAW 文件拍摄时间。\n"
        "请使用命令 pip install exifread 安装后重新启动程序。"
    )
    sys.exit(1)

# ---------- 常量 ----------
# 动态获取所有存在的磁盘根目录作为禁止目录
def get_all_drive_roots():
    drives = []
    for letter in string.ascii_uppercase:
        root = f"{letter}:\\"
        if os.path.exists(root):
            drives.append(root)
    return drives

FORBIDDEN_DIRS = get_all_drive_roots() + [
    r"C:\Windows",
    r"C:\Program Files",
    r"C:\Program Files (x86)",
    r"C:\Users",
]

IMAGE_EXTS = {
    ".jpg", ".jpeg", ".dng", ".arw", ".tiff", ".tif",
    ".png", ".bmp", ".cr2", ".nef", ".orf",
}
DEFAULT_VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".wmv", ".flv", ".m4v", ".3gp", ".mpg", ".mpeg"}

# 整理识别正则：月份1-12，日期1-31，不补零
MD_PATTERN = re.compile(r'^(\d{1,2})-(\d{1,2})$')

# 日志文件名截断参数
MAX_FNAME_WIDTH = 60
TRUNC_PREFIX = 40
TRUNC_SUFFIX = 20  # 注意：包含可能的部分扩展名


def is_year_folder_organized(path):
    """检查一个文件夹是否是已整理的四位年份文件夹（内含至少一个 M-D 子目录）"""
    name = os.path.basename(path)
    if not (name.isdigit() and len(name) == 4):
        return False
    try:
        subdirs = [d for d in os.listdir(path) if os.path.isdir(os.path.join(path, d))]
    except PermissionError:
        return False
    for sd in subdirs:
        m = MD_PATTERN.match(sd)
        if m:
            month, day = int(m.group(1)), int(m.group(2))
            if 1 <= month <= 12 and 1 <= day <= 31:
                return True
    return False


def get_exif_date(filepath):
    """
    读取图片拍摄时间。优先使用 exifread（通用、支持 RAW），
    若失败则回退 Pillow（兼容性好）。
    返回 datetime 或 None。
    """
    # 方法一：exifread（支持 RAW / JPG / 几乎所有格式）
    try:
        with open(filepath, 'rb') as f:
            tags = exifread.process_file(f, details=False, stop_tag='DateTimeOriginal')
        # 优先 DateTimeOriginal，其次 DateTimeDigitized，最后 DateTime
        dt_str = None
        for tag_name in ('EXIF DateTimeOriginal', 'EXIF DateTimeDigitized', 'Image DateTime'):
            if tag_name in tags:
                dt_str = str(tags[tag_name])
                break
        if dt_str:
            return datetime.strptime(dt_str, '%Y:%m:%d %H:%M:%S')
    except Exception:
        pass

    # 方法二：Pillow 回退（主要用于常见图片格式）
    try:
        img = Image.open(filepath)
        exif = img._getexif()
        if exif:
            for tag, val in exif.items():
                if TAGS.get(tag) == "DateTimeOriginal":
                    return datetime.strptime(val, "%Y:%m:%d %H:%M:%S")
            for tag, val in exif.items():
                if TAGS.get(tag) == "DateTime":
                    return datetime.strptime(val, "%Y:%m:%d %H:%M:%S")
    except Exception:
        pass

    return None


def get_mtime(filepath):
    return datetime.fromtimestamp(os.path.getmtime(filepath))


def truncate_filename(filename):
    """按规则截断过长的文件名，返回适合日志显示的字符串"""
    if len(filename) <= MAX_FNAME_WIDTH:
        return filename
    # 取前 TRUNC_PREFIX 字符，后 TRUNC_SUFFIX 字符
    prefix = filename[:TRUNC_PREFIX]
    suffix = filename[-TRUNC_SUFFIX:] if len(filename) > TRUNC_SUFFIX else filename[TRUNC_PREFIX:]
    return f"{prefix}...{suffix}"


def format_timedelta(td):
    """将 timedelta 格式化为 HH:MM:SS"""
    total_seconds = int(td.total_seconds())
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02}"


def get_script_dir():
    """返回脚本所在目录（即 A）的绝对路径"""
    return os.path.dirname(os.path.abspath(__file__))


def is_forbidden(path):
    """检查路径是否在禁止列表中（不区分大小写）"""
    norm = os.path.normpath(path).lower()
    for forbid in FORBIDDEN_DIRS:
        forbid_norm = os.path.normpath(forbid).lower()
        if norm == forbid_norm:
            return True
    return False


# ---------- 主应用程序 ----------
class App:
    def __init__(self, root):
        self.root = root
        self.root.title("照片/视频整理器")
        self.root.geometry("800x750")
        self.root.minsize(700, 600)

        self.script_dir = get_script_dir()
        self.running = False
        self.start_time = None
        self.q = queue.Queue()

        # 安全检查
        if is_forbidden(self.script_dir):
            messagebox.showerror(
                "安全错误",
                f"出于安全考虑，禁止在此位置运行脚本：\n{self.script_dir}\n\n程序将退出。"
            )
            self.root.destroy()
            sys.exit(1)

        self.setup_ui()
        self.refresh_folder_list()   # 初始加载
        self.poll_queue()

    def setup_ui(self):
        # 顶部信息
        info_frame = ttk.Frame(self.root)
        info_frame.pack(fill=tk.X, padx=10, pady=5)
        ttk.Label(info_frame, text="工作目录：").pack(side=tk.LEFT)
        ttk.Label(info_frame, text=self.script_dir, foreground="blue").pack(side=tk.LEFT, padx=5)

        # 待处理文件夹区域
        folder_frame = ttk.LabelFrame(self.root, text="待处理文件夹（多选）", padding=5)
        folder_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        self.folder_canvas = tk.Canvas(folder_frame, height=120)
        scrollbar = ttk.Scrollbar(folder_frame, orient=tk.VERTICAL, command=self.folder_canvas.yview)
        self.folder_inner = ttk.Frame(self.folder_canvas)
        self.folder_inner.bind("<Configure>", lambda e: self.folder_canvas.configure(scrollregion=self.folder_canvas.bbox("all")))
        self.folder_canvas.create_window((0, 0), window=self.folder_inner, anchor=tk.NW)
        self.folder_canvas.configure(yscrollcommand=scrollbar.set)

        self.folder_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        btn_frame = ttk.Frame(folder_frame)
        btn_frame.pack(fill=tk.X, pady=5)
        ttk.Button(btn_frame, text="全选", command=self.select_all).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="取消全选", command=self.deselect_all).pack(side=tk.LEFT, padx=5)

        # 新增：包括已整理年份文件夹选项
        self.include_organized_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(folder_frame, text="包括已整理年份文件夹（如2025等）",
                        variable=self.include_organized_var,
                        command=self.refresh_folder_list).pack(anchor=tk.W, pady=2)

        self.folder_checkboxes = {}  # 文件夹路径 -> IntVar

        # 模式选择
        mode_frame = ttk.LabelFrame(self.root, text="操作模式", padding=5)
        mode_frame.pack(fill=tk.X, padx=10, pady=5)
        self.mode_var = tk.StringVar(value="copy")
        ttk.Radiobutton(mode_frame, text="复制（保留原始文件）", variable=self.mode_var, value="copy").pack(anchor=tk.W)
        ttk.Radiobutton(mode_frame, text="移动（移走文件后删除空目录）", variable=self.mode_var, value="move").pack(anchor=tk.W)

        # 视频扩展名
        video_frame = ttk.LabelFrame(self.root, text="视频扩展名（逗号分隔，不含点）", padding=5)
        video_frame.pack(fill=tk.X, padx=10, pady=5)
        self.video_ext_var = tk.StringVar(value="mp4,mov,avi,mkv,wmv,flv,m4v,3gp,mpg,mpeg")
        ttk.Entry(video_frame, textvariable=self.video_ext_var).pack(fill=tk.X)

        # 开始按钮
        self.start_btn = ttk.Button(self.root, text="开始整理", command=self.start_processing)
        self.start_btn.pack(pady=10)

        # 进度条
        self.progress = ttk.Progressbar(self.root, mode='determinate')
        self.progress.pack(fill=tk.X, padx=10, pady=5)
        self.status_var = tk.StringVar(value="就绪")
        ttk.Label(self.root, textvariable=self.status_var).pack(anchor=tk.W, padx=10)

        # 日志区域
        log_frame = ttk.LabelFrame(self.root, text="运行日志", padding=5)
        log_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        self.log_text = tk.Text(log_frame, height=12, wrap=tk.WORD, state=tk.DISABLED)
        scroll = ttk.Scrollbar(log_frame, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scroll.set)
        self.log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)

    def log(self, msg):
        """向日志区域追加消息（线程安全）"""
        self.q.put(("log", msg))

    def update_status(self, msg):
        self.q.put(("status", msg))

    def update_progress(self, value):
        self.q.put(("progress", value))

    def poll_queue(self):
        """定时从队列中取出 UI 更新"""
        while not self.q.empty():
            try:
                item = self.q.get_nowait()
                if item[0] == "log":
                    self.log_text.configure(state=tk.NORMAL)
                    self.log_text.insert(tk.END, item[1] + "\n")
                    self.log_text.see(tk.END)
                    self.log_text.configure(state=tk.DISABLED)
                elif item[0] == "status":
                    self.status_var.set(item[1])
                elif item[0] == "progress":
                    self.progress["value"] = item[1]
                elif item[0] == "done":
                    self.finish_processing(item[1])
            except queue.Empty:
                break
        self.root.after(100, self.poll_queue)

    def refresh_folder_list(self):
        """重新加载待处理文件夹列表（响应复选框切换）"""
        self.check_pending_folders()

    def check_pending_folders(self):
        """扫描 A 下的一级子目录，填充待处理列表，受 include_organized_var 控制"""
        # 清空已有
        for widget in self.folder_inner.winfo_children():
            widget.destroy()
        self.folder_checkboxes.clear()

        try:
            entries = os.listdir(self.script_dir)
        except Exception:
            entries = []

        include_organized = self.include_organized_var.get()
        pending = []
        for name in entries:
            full = os.path.join(self.script_dir, name)
            if os.path.isdir(full):
                if not include_organized and is_year_folder_organized(full):
                    continue   # 跳过已整理文件夹
                pending.append((name, full))

        if not pending:
            ttk.Label(self.folder_inner, text="无待处理文件夹").pack(anchor=tk.W)
            self.start_btn.configure(state=tk.DISABLED)
            return

        self.start_btn.configure(state=tk.NORMAL)

        for name, full in sorted(pending):
            var = tk.IntVar(value=1 if name == "未分类" else 0)  # 默认勾选“未分类”
            cb = ttk.Checkbutton(self.folder_inner, text=name, variable=var)
            cb.pack(anchor=tk.W, pady=1)
            self.folder_checkboxes[full] = var

    def select_all(self):
        for var in self.folder_checkboxes.values():
            var.set(1)

    def deselect_all(self):
        for var in self.folder_checkboxes.values():
            var.set(0)

    def get_selected_folders(self):
        return [path for path, var in self.folder_checkboxes.items() if var.get() == 1]

    def start_processing(self):
        selected = self.get_selected_folders()
        if not selected:
            messagebox.showwarning("提示", "请至少选择一个待处理的文件夹。")
            return

        if self.running:
            messagebox.showwarning("提示", "正在运行中，请等待完成。")
            return

        mode = self.mode_var.get()
        video_ext_str = self.video_ext_var.get().strip()
        video_set = set()
        for ext in video_ext_str.split(","):
            ext = ext.strip().lower()
            if ext:
                if not ext.startswith("."):
                    ext = "." + ext
                video_set.add(ext)

        self.running = True
        self.start_btn.configure(state=tk.DISABLED)
        self.progress["value"] = 0
        self.status_var.set("正在扫描...")
        self.log_text.configure(state=tk.NORMAL)
        self.log_text.delete(1.0, tk.END)
        self.log_text.configure(state=tk.DISABLED)
        self.start_time = time.time()

        # 在后台线程执行
        threading.Thread(
            target=self.run,
            args=(selected, mode, video_set),
            daemon=True
        ).start()

    def run(self, src_folders, mode, video_set):
        conn = sqlite3.connect(":memory:")
        c = conn.cursor()
        c.execute("""
            CREATE TABLE files (
                id INTEGER PRIMARY KEY,
                base_name TEXT,
                ext TEXT,
                full_path TEXT UNIQUE,
                category TEXT,
                has_time INTEGER DEFAULT 1,
                year INTEGER,
                month_day TEXT,
                source_root TEXT
            )
        """)
        conn.commit()

        # 收集所有勾选文件夹内的文件
        all_files = []
        for src in src_folders:
            for dirpath, _, filenames in os.walk(src):
                for fname in filenames:
                    full = os.path.join(dirpath, fname)
                    base, ext = os.path.splitext(fname)
                    ext = ext.lower()
                    # 分类
                    if ext in IMAGE_EXTS:
                        cat = "image"
                    elif ext in video_set:
                        cat = "video"
                    else:
                        cat = "other"
                    all_files.append((base, ext, full, cat, src))

        total = len(all_files)
        self.progress.configure(maximum=total)
        self.log(f"共扫描到 {total} 个文件，正在解析时间...")

        # 入库并获取时间
        for i, (base, ext, full, cat, src) in enumerate(all_files):
            self.update_progress(i + 1)
            if i % 100 == 0:
                self.update_status(f"解析时间 {i+1}/{total}")

            if cat == "image":
                dt = get_exif_date(full)
                if dt is None:
                    # 无 EXIF 时间，不移动
                    year, md, has_t = 0, "", 0
                    self.log(f"⚠ 无法获取拍摄时间，将留在原处：{full}")
                else:
                    year, md, has_t = dt.year, f"{dt.month}-{dt.day}", 1
            else:
                dt = get_mtime(full)
                year, md, has_t = dt.year, f"{dt.month}-{dt.day}", 1

            c.execute("INSERT INTO files VALUES (NULL,?,?,?,?,?,?,?,?)",
                      (base, ext, full, cat, has_t, year, md, src))
        conn.commit()

        self.log("时间解析完毕，开始配对处理...")
        self.update_status("配对中...")

        # 获取所有有时间并且需要移动的文件（排除 has_time=0）
        c.execute("SELECT id, base_name, ext, full_path, year, month_day, category, source_root FROM files WHERE has_time=1")
        rows = c.fetchall()

        # 构建 base_name -> {ext: (id, path, year, md, cat, src)}
        base_map = defaultdict(dict)
        for rid, bname, ext, path, yr, md, cat, src in rows:
            base_map[bname][ext] = (rid, path, yr, md, cat, src)

        pairs = []       # (type, raw_path, jpg_path, year, md, raw_src)
        paired_ids = set()
        video_xml_pairs = []  # (video_path, xml_path, year, md, src)

        # ---------- RAW+JPG 配对保持不变 ----------
        for bname, exts in base_map.items():
            has_dng = '.dng' in exts
            has_arw = '.arw' in exts
            jpg_ext = '.jpg' if '.jpg' in exts else ('.jpeg' if '.jpeg' in exts else None)

            if has_dng and jpg_ext and has_arw:
                pass

            if has_dng and jpg_ext:
                rid, rpath, yr, md, _, src = exts['.dng']
                jid, jpath, _, _, _, _ = exts[jpg_ext]
                pairs.append(('DJI', rpath, jpath, yr, md))
                paired_ids.update([rid, jid])
                # xmp 跟随
                if '.xmp' in exts:
                    xid, xpath, _, _, _, _ = exts['.xmp']
                    pairs.append(('DJI_XMP', xpath, '', yr, md))
                    paired_ids.add(xid)
            elif has_arw and jpg_ext:
                rid, rpath, yr, md, _, src = exts['.arw']
                jid, jpath, _, _, _, _ = exts[jpg_ext]
                pairs.append(('SONY', rpath, jpath, yr, md))
                paired_ids.update([rid, jid])
                if '.xmp' in exts:
                    xid, xpath, _, _, _, _ = exts['.xmp']
                    pairs.append(('SONY_XMP', xpath, '', yr, md))
                    paired_ids.add(xid)

        # ---------- 视频与 XML 智能配对（支持文件名前缀匹配） ----------
        # 建立所有未配对的视频和 XML 列表
        video_files = []   # (fid, path, year, md, src)
        xml_files = []     # (fid, path, year, md, src)
        for bname, exts in base_map.items():
            for ext, (fid, path, yr, md, cat, src) in exts.items():
                if fid in paired_ids:
                    continue
                if cat == 'video':
                    video_files.append((fid, path, yr, md, src, bname))
                elif ext == '.xml':
                    xml_files.append((fid, path, yr, md, src, bname))

        # 对每个视频，寻找一个 XML 文件，其 base_name 以该视频的 base_name 开头
        used_xml_ids = set()
        for vfid, vpath, yr, md, src, vbase in video_files:
            # 已在配对中跳过
            if vfid in paired_ids:
                continue
            # 寻找一个未配对的 XML，其 base_name 以 vbase 开头
            for xfid, xpath, xyr, xmd, xsrc, xbase in xml_files:
                if xfid in used_xml_ids:
                    continue
                if xbase.startswith(vbase):
                    video_xml_pairs.append((vpath, xpath, yr, md))
                    paired_ids.update([vfid, xfid])
                    used_xml_ids.add(xfid)
                    break  # 一个视频只配对一个 XML

        # 孤立且有时间文件（未配对）
        c.execute("SELECT id, base_name, ext, full_path, year, month_day, category, source_root FROM files WHERE has_time=1")
        isolated = []
        for row in c.fetchall():
            if row[0] not in paired_ids:
                isolated.append(row)

        # 无时间文件（全部未移动）
        c.execute("SELECT id, base_name, ext, full_path, category, source_root FROM files WHERE has_time=0")
        unmoved = c.fetchall()

        # 开始移动/复制
        stats = {
            "DJI": 0, "SONY": 0, "video": 0, "other": 0, "unmoved": len(unmoved), "deleted_dirs": 0
        }
        unmoved_by_source = defaultdict(list)  # 源文件夹 -> [(完整路径, 截断文件名)]
        for row in unmoved:
            src = row[5]
            full = row[3]
            fname = os.path.basename(full)
            truncated = truncate_filename(fname)
            unmoved_by_source[src].append((full, truncated))

        def transfer(src_path, dst_path):
            """复制或移动文件，处理重名"""
            if os.path.exists(dst_path):
                base, ext = os.path.splitext(dst_path)
                counter = 1
                while True:
                    new_dst = f"{base}_{counter}{ext}"
                    if not os.path.exists(new_dst):
                        dst_path = new_dst
                        break
                    counter += 1
            if mode == 'copy':
                shutil.copy2(src_path, dst_path)
            else:
                shutil.move(src_path, dst_path)

        total_ops = len(pairs) + len(video_xml_pairs) + len(isolated)
        processed = 0
        self.progress.configure(maximum=total_ops)

        # 处理 RAW+JPG 配对
        for item in pairs:
            processed += 1
            self.update_progress(processed)
            self.update_status(f"移动配对文件 {processed}/{total_ops}")

            if item[0] in ('DJI', 'SONY'):
                brand, raw, jpg, yr, md = item
                date_dir = os.path.join(self.script_dir, str(yr), md)
                raw_dst = os.path.join(date_dir, brand, "RAW")
                jpg_dst = os.path.join(date_dir, brand, "JPG")
                os.makedirs(raw_dst, exist_ok=True)
                os.makedirs(jpg_dst, exist_ok=True)
                transfer(raw, os.path.join(raw_dst, os.path.basename(raw)))
                transfer(jpg, os.path.join(jpg_dst, os.path.basename(jpg)))
                if brand == 'DJI':
                    stats["DJI"] += 1
                else:
                    stats["SONY"] += 1
            elif item[0] in ('DJI_XMP', 'SONY_XMP'):
                _, xmp_path, _, yr, md = item
                brand = 'DJI' if 'DJI' in item[0] else 'SONY'
                date_dir = os.path.join(self.script_dir, str(yr), md, brand, "RAW")
                os.makedirs(date_dir, exist_ok=True)
                transfer(xmp_path, os.path.join(date_dir, os.path.basename(xmp_path)))

        # 处理视频+XML
        for vpath, xpath, yr, md in video_xml_pairs:
            processed += 1
            self.update_progress(processed)
            self.update_status(f"移动视频 {processed}/{total_ops}")
            date_dir = os.path.join(self.script_dir, str(yr), md)
            video_dir = os.path.join(date_dir, "VIDEO")
            os.makedirs(video_dir, exist_ok=True)
            transfer(vpath, os.path.join(video_dir, os.path.basename(vpath)))
            transfer(xpath, os.path.join(video_dir, os.path.basename(xpath)))
            stats["video"] += 2   # 视频+XML 计为 2 个文件

        # 处理孤立文件
        for fid, bname, ext, path, yr, md, cat, src in isolated:
            processed += 1
            self.update_progress(processed)
            self.update_status(f"移动孤立文件 {processed}/{total_ops}")

            date_dir = os.path.join(self.script_dir, str(yr), md)
            if cat == 'video':
                target = os.path.join(date_dir, "VIDEO")
                os.makedirs(target, exist_ok=True)
                transfer(path, os.path.join(target, os.path.basename(path)))
                stats["video"] += 1
            else:
                os.makedirs(date_dir, exist_ok=True)
                transfer(path, os.path.join(date_dir, os.path.basename(path)))
                stats["other"] += 1

        # 移动模式下删除源文件夹内的空子目录
        if mode == 'move':
            removed = 0
            for src in src_folders:
                for dirpath, dirnames, _ in os.walk(src, topdown=False):
                    # 不删除源文件夹本身
                    if dirpath == src:
                        continue
                    try:
                        if not os.listdir(dirpath):
                            os.rmdir(dirpath)
                            removed += 1
                    except OSError:
                        pass
            stats["deleted_dirs"] = removed
            self.log(f"已删除空子目录：{removed} 个")

        # 生成统计
        elapsed = time.time() - self.start_time
        elapsed_str = format_timedelta(timedelta(seconds=elapsed))
        summary = (
            f"========== 整理完成 ==========\n"
            f"DJI 配对组：{stats['DJI']}\n"
            f"SONY 配对组：{stats['SONY']}\n"
            f"视频文件数：{stats['video']}\n"
            f"其他文件数：{stats['other']}\n"
            f"因缺少时间未移动：{stats['unmoved']}\n"
            f"删除的空目录：{stats['deleted_dirs']} 个\n"
            f"总耗时：{elapsed_str}\n"
            f"================================"
        )
        self.log(summary)

        # 写入警告日志
        warnings_path = os.path.join(self.script_dir, f"warnings-{datetime.now().strftime('%Y-%m-%d')}.txt")
        try:
            with open(warnings_path, "a", encoding="utf-8") as wf:
                wf.write(f"\n========== 运行开始: {datetime.fromtimestamp(self.start_time).strftime('%Y-%m-%d %H:%M:%S')} ==========\n")
                wf.write(f"本次耗时: {elapsed_str}\n")
                wf.write("最终处理统计:\n")
                wf.write(f" DJI: {stats['DJI']}, SONY: {stats['SONY']}, 视频: {stats['video']}, 其他: {stats['other']}, 未移动: {stats['unmoved']}, 删除空目录: {stats['deleted_dirs']}\n")
                wf.write("\n")
                if not unmoved_by_source:
                    wf.write("无未移动文件\n")
                else:
                    for src in sorted(unmoved_by_source.keys()):
                        wf.write(f"\n--- 源: {src} ---\n")
                        for full, truncated in unmoved_by_source[src]:
                            wf.write(f"位置: {full}\n")
                            wf.write(f"      {truncated}\n")
                wf.write("\n")
        except Exception as e:
            self.log(f"⚠ 写入警告文件失败：{e}")

        # 完成，通知主线程
        self.q.put(("done", (summary, elapsed_str)))

    def finish_processing(self, args):
        summary, elapsed = args
        self.running = False
        self.start_btn.configure(state=tk.NORMAL)
        self.status_var.set("完成")
        self.progress["value"] = 0
        messagebox.showinfo("整理完成", summary)


if __name__ == "__main__":
    root = tk.Tk()
    app = App(root)
    root.mainloop()