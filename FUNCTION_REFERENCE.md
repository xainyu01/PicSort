# 照片/视频整理器 代码函数说明文档

本文档详细解释了 `photo_organizer.py` 中每个函数的功能、参数、返回值及注意事项。

---

## 顶层函数

### `get_all_drive_roots()`
- **功能**：动态检测当前系统中存在的所有磁盘根目录（例如 `C:\`、`D:\` 等），返回列表。
- **参数**：无。
- **返回值**：`List[str]`，存在的盘符根目录路径列表。
- **说明**：
  - 遍历 `A` 到 `Z` 的盘符，若 `{盘符}:\` 存在（通过 `os.path.exists` 判断），则加入列表。
  - 用于后续禁止运行的目录列表（`FORBIDDEN_DIRS`），避免程序在磁盘根目录直接运行。

---

### `is_year_folder_organized(path)`
- **功能**：判断一个路径是否为“已整理”的年份文件夹。
- **参数**：
  - `path` (str)：待检查的文件夹绝对路径。
- **返回值**：`bool`。
  - `True`：满足两个条件：① 目录名是四位纯数字；② 目录下至少存在一个直接子目录，其名称匹配 `月-日` 格式（如 `3-5`、`12-1`，月 1–12，日 1–31，不补零）。
  - `False`：不满足任何一条，或遇到权限错误时返回 `False`。
- **说明**：
  - 用于自动识别已整理过的年份目录，配合复选框决定是否在待处理列表中跳过。
  - 使用了正则 `MD_PATTERN = re.compile(r'^(\d{1,2})-(\d{1,2})$')` 进行匹配。

---

### `get_exif_date(filepath)`
- **功能**：尝试从图片文件中读取拍摄时间（EXIF 信息）。
- **参数**：
  - `filepath` (str)：图片文件的完整路径。
- **返回值**：`datetime.datetime` 或 `None`。
  - 成功读取到有效时间则返回 `datetime` 对象。
  - 所有方法均失败时返回 `None`。
- **实现细节**：
  - **方法一（优先）**：使用 `exifread` 库打开文件，查找标签 `EXIF DateTimeOriginal` → `EXIF DateTimeDigitized` → `Image DateTime`，取第一个存在的值，解析为 `%Y:%m:%d %H:%M:%S` 格式。
  - **方法二（回退）**：若 `exifread` 失败或未找到，使用 `Pillow` 打开图片，尝试获取 `_getexif()` 字典，查找标签名 `DateTimeOriginal`，其次 `DateTime`。
  - 任何异常均被捕获，继续执行回退逻辑。
- **说明**：
  - 设计为两种方式互补，以覆盖更多文件格式（尤其是 RAW 格式）。
  - 对于未找到任何时间的图片，调用者（`run` 方法）将不会移动该文件，并记录警告。

---

### `get_mtime(filepath)`
- **功能**：获取文件的最后修改时间。
- **参数**：
  - `filepath` (str)：文件路径。
- **返回值**：`datetime.datetime`。
- **说明**：直接调用 `os.path.getmtime` 并转换为 `datetime` 对象，用于视频等非图片文件的时间来源。

---

### `truncate_filename(filename)`
- **功能**：将过长的文件名截断，用于日志输出时保持格式整齐。
- **参数**：
  - `filename` (str)：原始文件名（含扩展名）。
- **返回值**：`str`。
- **规则**：
  - 若长度 ≤ `MAX_FNAME_WIDTH`（60 字符），直接返回。
  - 否则，取前 `TRUNC_PREFIX`（40 个字符）和后 `TRUNC_SUFFIX`（20 个字符），中间用 `...` 连接。
  - 如果文件名总长度不足截取后缀所需，则后缀部分取剩余全部字符。
- **说明**：该函数仅用于生成警告日志中的文件名显示，不会修改真实文件。

---

### `format_timedelta(td)`
- **功能**：将 `datetime.timedelta` 对象格式化为 `HH:MM:SS` 字符串。
- **参数**：
  - `td` (timedelta)：时间差。
- **返回值**：`str`，格式如 `"00:05:32"`。
- **说明**：用于将程序运行耗时转换为可读形式，展示在统计信息和日志中。

---

### `get_script_dir()`
- **功能**：返回当前脚本文件所在的目录的绝对路径（即工作目录 A）。
- **返回值**：`str`。
- **说明**：依赖 `os.path.dirname(os.path.abspath(__file__))`，确保无论从何处启动脚本，都能准确定位。

---

### `is_forbidden(path)`
- **功能**：检查给定路径是否在禁止目录列表中。
- **参数**：
  - `path` (str)：需要检查的路径。
- **返回值**：`bool`。
  - 若标准化后的路径（`os.path.normpath`）与 `FORBIDDEN_DIRS` 中的任意项（同样标准化）相等（不区分大小写）则返回 `True`，否则 `False`。
- **说明**：用于安全校验，防止脚本在系统关键目录运行。

---

## 类 `App` 的方法

### `__init__(self, root)`
- **功能**：初始化应用程序主窗口。
- **参数**：
  - `root`：Tkinter 的 `Tk` 实例，作为主窗口。
- **属性设置**：
  - `self.script_dir`：调用 `get_script_dir()` 获取工作目录。
  - `self.running`：任务运行状态标志，初始 `False`。
  - `self.start_time`：记录开始时间。
  - `self.q`：`queue.Queue()`，用于线程安全的 UI 更新。
  - 安全检查：若 `self.script_dir` 为禁止目录，弹出错误对话框并退出程序。
  - 调用 `setup_ui()` 构建界面。
  - 调用 `refresh_folder_list()` 加载待处理文件夹列表。
  - 调用 `poll_queue()` 启动队列轮询。

---

### `setup_ui(self)`
- **功能**：创建并布局所有 GUI 控件。
- **包含的主要组件**：
  - 工作目录显示标签。
  - 带滚动条的待处理文件夹列表（Canvas + Frame），内部放置复选框。
  - “包括已整理年份文件夹”复选框。
  - 全选/取消全选按钮。
  - 操作模式（复制/移动）单选按钮。
  - 视频扩展名输入框。
  - 开始整理按钮。
  - 进度条和状态标签。
  - 只读的日志文本框（带滚动条）。
- **说明**：
  - 文件夹列表通过 `self.folder_inner` 动态生成复选框，每个复选框与一个 `IntVar` 绑定，保存到 `self.folder_checkboxes` 字典（键为路径，值为变量）。
  - 复选框的默认状态在 `check_pending_folders` 中设置。

---

### `log(self, msg)`
- **功能**：线程安全地向界面日志区域追加一条消息。
- **参数**：
  - `msg` (str)：要显示的日志文本。
- **实现**：将 `("log", msg)` 元组放入队列 `self.q`，由主线程的 `poll_queue` 方法取出并插入文本框。

---

### `update_status(self, msg)`
- **功能**：线程安全地更新状态栏文字。
- **参数**：
  - `msg` (str)：状态信息。
- **实现**：放入队列 `("status", msg)`。

---

### `update_progress(self, value)`
- **功能**：线程安全地更新进度条的值。
- **参数**：
  - `value` (int)：进度值。
- **实现**：放入队列 `("progress", value)`。

---

### `poll_queue(self)`
- **功能**：定时（每 100 毫秒）检查队列并执行主线程 UI 更新。
- **处理的消息类型**：
  - `"log"`：将文本插入日志文本框并滚动到底部。
  - `"status"`：设置状态标签文本。
  - `"progress"`：更新进度条 `value` 属性。
  - `"done"`：调用 `finish_processing` 方法，传入附加数据。
- **说明**：通过 `self.root.after(100, self.poll_queue)` 实现持续轮询，避免直接在工作线程操作 Tkinter 组件。

---

### `refresh_folder_list(self)`
- **功能**：响应“包括已整理年份文件夹”复选框的变化，重新加载待处理文件夹列表。
- **实现**：直接调用 `self.check_pending_folders()`。

---

### `check_pending_folders(self)`
- **功能**：扫描工作目录 A 下的一级子目录，根据 `include_organized_var` 的值填充复选框列表。
- **逻辑**：
  1. 清空 `self.folder_inner` 下的所有子控件和 `self.folder_checkboxes`。
  2. 列出 A 下的所有条目，仅保留目录。
  3. 若未勾选“包括已整理年份文件夹”，则跳过所有 `is_year_folder_organized` 返回 `True` 的目录。
  4. 将剩余目录排序后，为每个目录创建复选框，默认仅勾选名为 `"未分类"` 的文件夹，其他不勾选。
  5. 若无任何目录，显示提示并禁用开始按钮。
- **说明**：每次调用都会完全重建复选框列表，确保与复选框状态同步。

---

### `select_all(self)`
- **功能**：将所有待处理文件夹的复选框设置为选中状态。
- **实现**：遍历 `self.folder_checkboxes.values()`，每个 `IntVar` 设为 `1`。

---

### `deselect_all(self)`
- **功能**：将所有待处理文件夹的复选框设置为未选中状态。
- **实现**：遍历 `self.folder_checkboxes.values()`，每个 `IntVar` 设为 `0`。

---

### `get_selected_folders(self)`
- **功能**：获取当前用户勾选的文件夹路径列表。
- **返回值**：`List[str]`。
- **实现**：从 `self.folder_checkboxes` 中筛选 `var.get() == 1` 的路径。

---

### `start_processing(self)`
- **功能**：响应用户点击“开始整理”按钮，启动后台整理线程。
- **流程**：
  1. 获取勾选的文件夹列表，若无则弹出警告。
  2. 若已有任务在运行（`self.running`），提示等待。
  3. 解析视频扩展名输入框，构造扩展名集合（自动补点，转小写）。
  4. 设置运行标志，禁用按钮，清空日志，初始化进度条和开始时间。
  5. 启动守护线程执行 `self.run`，传入选中文件夹、模式、视频扩展名集合。
- **说明**：所有实际工作在新线程中执行，避免阻塞 UI。

---

### `run(self, src_folders, mode, video_set)`
- **功能**：后台核心处理逻辑。扫描源文件夹、解析时间、配对文件、执行复制/移动、生成日志和警告文件。
- **参数**：
  - `src_folders` (List[str])：用户勾选的源文件夹绝对路径列表。
  - `mode` (str)：操作模式，`"copy"` 或 `"move"`。
  - `video_set` (Set[str])：视为视频的扩展名集合（带点，小写）。
- **主要步骤**：
  1. 创建内存中的 SQLite 数据库 (`:memory:`)，用于存储文件信息。
  2. 遍历每个源文件夹，用 `os.walk` 收集所有文件，分类为 `image`、`video`、`other`。
  3. 对每个文件：
     - 若为图片，调用 `get_exif_date` 获取拍摄时间，若失败则标记 `has_time=0` 并记录日志。
     - 若为视频或其他，调用 `get_mtime` 获取修改时间。
     - 将文件信息插入数据库。
  4. 查询所有 `has_time=1` 的文件，按 `base_name` 分组，进行配对：
     - RAW+JPG 配对：`.dng` 和 `.arw` 分别与同名 `.jpg/.jpeg` 配对，生成配对记录 `(brand, raw_path, jpg_path, year, md)`，以及附属 `.xmp` 记录。
     - 视频与 XML 配对：遍历未配对的视频，查找第一个 `base_name` 以视频 `base_name` 为前缀的 `.xml` 文件，配对后加入 `video_xml_pairs`。
  5. 找出孤立文件（有时间的未配对文件）和无时间文件（`has_time=0`）。
  6. 定义内部函数 `transfer(src_path, dst_path)` 实现复制或移动，并处理重名（自动添加 `_1`、`_2`）。
  7. 按处理顺序：
     - 处理 RAW+JPG 配对（含附属 XMP），文件归入相应 `RAW/`、`JPG/` 目录。
     - 处理视频+XML 配对，归入 `VIDEO/`。
     - 处理孤立文件：视频进入 `VIDEO/`，其他直接放入日期目录。
  8. 若为移动模式，遍历源文件夹删除所有空子目录（不删除源文件夹本身）。
  9. 生成统计摘要日志，写入 `warnings-YYYY-MM-DD.txt`（包含未移动文件的分组列表，文件名截断处理）。
  10. 通过队列发送 `("done", ...)` 通知主线程。
- **说明**：
  - 该函数是程序的核心，线程安全地更新进度和状态。
  - 使用 `sqlite3` 内存数据库方便中间数据的组织和查询。

**内部函数 `transfer(src_path, dst_path)`**
- **功能**：安全地将文件从 `src_path` 复制或移动到 `dst_path`，自动处理文件名冲突。
- **参数**：
  - `src_path` (str)：源文件路径。
  - `dst_path` (str)：目标文件路径。
- **实现**：若目标已存在，则在文件名基名后添加 `_1`、`_2`... 直到不冲突，然后调用 `shutil.copy2` 或 `shutil.move`。

---

### `finish_processing(self, args)`
- **功能**：处理完成后由主线程调用，用于恢复界面状态并弹出统计信息对话框。
- **参数**：
  - `args` (tuple)：包含 `(summary, elapsed)` 的元组，其中 `summary` 为统计文本，`elapsed` 为耗时字符串。
- **操作**：
  - 重置 `self.running` 为 `False`。
  - 启用开始按钮。
  - 更新状态为“完成”，重置进度条。
  - 弹出 `messagebox.showinfo` 显示整理统计。

---

## 主程序入口

```python
if __name__ == "__main__":
    root = tk.Tk()
    app = App(root)
    root.mainloop()
```

- **功能**：创建 Tkinter 根窗口，实例化 `App` 类，进入事件循环。

