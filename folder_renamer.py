# -*- coding: utf-8 -*-
"""
文件夹批量重命名工具（Windows 图形界面）

功能：
  1. 按顺序命名：前缀 + 序号（补零） + 后缀，支持起始序号、步长、排序方式
  2. 查找替换：普通文本替换 / 正则表达式替换
  3. 预览 + 冲突检查 + 两阶段重命名（避免 A->B、B->A 互相冲突）
  4. 撤销上一次操作

依赖：Python 标准库（tkinter），无需第三方库。
"""

import json
import re
import sys
import uuid
from datetime import datetime
from pathlib import Path

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

UNDO_FILE = Path.home() / ".folder_renamer_history.json"
MAX_HISTORY = 20
INVALID_CHARS = set('\\/:*?"<>|')
RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *{f"COM{i}" for i in range(1, 10)},
    *{f"LPT{i}" for i in range(1, 10)},
}


# ---------------------------------------------------------------- 工具函数

def natural_key(name: str):
    """自然排序：文件夹2 排在 文件夹10 前面"""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def list_subfolders(parent: Path):
    out = []
    for p in parent.iterdir():
        try:
            if p.is_dir() and not p.is_symlink():
                out.append(p)
        except OSError:
            continue
    return out


def validate_plan(folders, new_names):
    """检查目标名称是否合法、是否重名、是否与其他文件夹冲突"""
    errors = []
    if not folders:
        return ["没有可重命名的文件夹"]

    parent = folders[0].parent
    try:
        existing = {p.name.lower() for p in parent.iterdir()}
    except OSError as e:
        return [f"无法读取目录：{e}"]

    old_lower = {f.name.lower() for f in folders}
    seen = {}

    for f, nn in zip(folders, new_names):
        if not nn:
            errors.append(f"[{f.name}] 新名称为空")
            continue
        bad = [c for c in nn if c in INVALID_CHARS]
        if bad:
            errors.append(f"[{f.name}] 含非法字符：{' '.join(bad)}")
        if nn != nn.strip() or nn.endswith("."):
            errors.append(f"[{f.name}] 首尾不能有空格，结尾不能是点")
        if nn.split(".")[0].upper() in RESERVED_NAMES:
            errors.append(f"[{f.name}] {nn} 是 Windows 保留名称")
        if len(nn) > 255:
            errors.append(f"[{f.name}] 名称过长（超过 255 字符）")

        key = nn.lower()
        if key in seen:
            errors.append(f"[{f.name}] 与 [{seen[key]}] 目标重名：{nn}")
        else:
            seen[key] = f.name

        if key in existing and key not in old_lower:
            errors.append(f"[{f.name}] 目标名 {nn} 已被其他文件夹占用")

    return errors


def apply_rename(plan):
    """
    plan: [(Path, new_name), ...]
    两阶段重命名，返回 (records, errors)
    records: [[旧路径, 新路径], ...]
    """
    records = []
    errors = []
    temps = []

    # 阶段一：全部改成临时名
    for path, new_name in plan:
        if path.name == new_name:
            temps.append(None)
            continue
        tmp = path.parent / f".renametmp_{uuid.uuid4().hex[:12]}"
        try:
            path.rename(tmp)
            temps.append(tmp)
        except OSError as e:
            errors.append(f"{path.name}：{e}")
            temps.append(None)

    # 阶段二：临时名改成目标名
    for (path, new_name), tmp in zip(plan, temps):
        if tmp is None:
            continue
        target = path.parent / new_name
        try:
            tmp.rename(target)
            records.append([str(path), str(target)])
        except OSError as e:
            errors.append(f"{path.name} -> {new_name}：{e}")
            try:
                tmp.rename(path)  # 恢复原名
            except OSError:
                pass

    return records, errors


def load_history():
    if not UNDO_FILE.exists():
        return []
    try:
        data = json.loads(UNDO_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_history(history):
    try:
        UNDO_FILE.write_text(
            json.dumps(history[-MAX_HISTORY:], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError:
        pass


def undo_records(records):
    """records: [[旧路径, 新路径], ...]，把新路径改回旧路径"""
    errors = []
    temps = []
    for old, new in records:
        p = Path(new)
        tmp = p.parent / f".renametmp_{uuid.uuid4().hex[:12]}"
        try:
            if p.exists():
                p.rename(tmp)
                temps.append(tmp)
            else:
                temps.append(None)
                errors.append(f"找不到：{new}")
        except OSError as e:
            temps.append(None)
            errors.append(f"{new}：{e}")

    for (old, new), tmp in zip(records, temps):
        if tmp is None:
            continue
        try:
            tmp.rename(Path(old))
        except OSError as e:
            errors.append(f"恢复 {old}：{e}")
    return errors


# ---------------------------------------------------------------- 界面

class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.folders = []   # list[Path]
        self.plan = []      # list[(Path, new_name)]
        self._build_ui()
        self.refresh_undo_state()

    # ---------- 界面搭建
    def _build_ui(self):
        root = self.root
        root.title("文件夹批量重命名工具 v1.0")
        root.geometry("900x640")
        root.minsize(760, 540)

        style = ttk.Style()
        try:
            style.theme_use("vista")
        except tk.TclError:
            pass
        style.configure("Treeview", rowheight=24, font=("Microsoft YaHei UI", 9))
        style.configure("Treeview.Heading", font=("Microsoft YaHei UI", 9, "bold"))

        # 顶部：选择文件夹
        top = ttk.Frame(root, padding=(12, 12, 12, 6))
        top.pack(fill="x")
        ttk.Label(top, text="目标文件夹：").pack(side="left")
        self.dir_var = tk.StringVar()
        ttk.Entry(top, textvariable=self.dir_var).pack(side="left", fill="x", expand=True, padx=6)
        ttk.Button(top, text="浏览...", command=self.browse).pack(side="left")
        ttk.Button(top, text="加载子文件夹", command=self.load).pack(side="left", padx=(6, 0))

        # 中部：列表
        mid = ttk.Frame(root, padding=(12, 6))
        mid.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(mid, columns=("old", "new"), show="headings", height=10)
        self.tree.heading("old", text="原名称")
        self.tree.heading("new", text="新名称（预览）")
        self.tree.column("old", width=380, anchor="w")
        self.tree.column("new", width=380, anchor="w")
        vsb = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        # 选项卡
        nb_frame = ttk.Frame(root, padding=(12, 0))
        nb_frame.pack(fill="x")
        self.notebook = ttk.Notebook(nb_frame)
        self.notebook.pack(fill="x")

        tab1 = ttk.Frame(self.notebook, padding=10)
        tab2 = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(tab1, text="  按顺序命名  ")
        self.notebook.add(tab2, text="  查找替换  ")

        # --- 选项卡1：顺序命名
        self.prefix_var = tk.StringVar(value="文件夹_")
        self.suffix_var = tk.StringVar(value="")
        self.start_var = tk.IntVar(value=1)
        self.step_var = tk.IntVar(value=1)
        self.digits_var = tk.IntVar(value=2)
        self.order_var = tk.StringVar(value="名称升序")

        ttk.Label(tab1, text="前缀：").grid(row=0, column=0, sticky="e")
        ttk.Entry(tab1, textvariable=self.prefix_var, width=18).grid(row=0, column=1, sticky="w", padx=(4, 12))
        ttk.Label(tab1, text="后缀：").grid(row=0, column=2, sticky="e")
        ttk.Entry(tab1, textvariable=self.suffix_var, width=18).grid(row=0, column=3, sticky="w", padx=(4, 12))
        ttk.Label(tab1, text="排序方式：").grid(row=0, column=4, sticky="e")
        ttk.Combobox(
            tab1, textvariable=self.order_var, state="readonly", width=14,
            values=["名称升序", "名称降序", "修改时间升序", "修改时间降序", "创建时间升序"],
        ).grid(row=0, column=5, sticky="w", padx=(4, 0))

        ttk.Label(tab1, text="起始序号：").grid(row=1, column=0, sticky="e", pady=(8, 0))
        ttk.Spinbox(tab1, from_=0, to=99999, textvariable=self.start_var, width=10).grid(
            row=1, column=1, sticky="w", padx=(4, 12), pady=(8, 0))
        ttk.Label(tab1, text="步长：").grid(row=1, column=2, sticky="e", pady=(8, 0))
        ttk.Spinbox(tab1, from_=1, to=9999, textvariable=self.step_var, width=10).grid(
            row=1, column=3, sticky="w", padx=(4, 12), pady=(8, 0))
        ttk.Label(tab1, text="序号位数：").grid(row=1, column=4, sticky="e", pady=(8, 0))
        ttk.Spinbox(tab1, from_=1, to=8, textvariable=self.digits_var, width=8).grid(
            row=1, column=5, sticky="w", padx=(4, 0), pady=(8, 0))

        # --- 选项卡2：查找替换
        self.find_var = tk.StringVar()
        self.repl_var = tk.StringVar()
        self.regex_var = tk.BooleanVar(value=False)
        self.case_var = tk.BooleanVar(value=False)

        ttk.Label(tab2, text="查找：").grid(row=0, column=0, sticky="e")
        ttk.Entry(tab2, textvariable=self.find_var, width=28).grid(row=0, column=1, sticky="w", padx=(4, 12))
        ttk.Label(tab2, text="替换为：").grid(row=0, column=2, sticky="e")
        ttk.Entry(tab2, textvariable=self.repl_var, width=28).grid(row=0, column=3, sticky="w", padx=(4, 0))
        ttk.Checkbutton(tab2, text="使用正则表达式", variable=self.regex_var).grid(
            row=1, column=1, sticky="w", pady=(8, 0))
        ttk.Checkbutton(tab2, text="区分大小写", variable=self.case_var).grid(
            row=1, column=3, sticky="w", pady=(8, 0))

        # 按钮
        btns = ttk.Frame(root, padding=(12, 10))
        btns.pack(fill="x")
        ttk.Button(btns, text="生成预览", command=self.preview).pack(side="left")
        ttk.Button(btns, text="执行重命名", command=self.execute).pack(side="left", padx=(8, 0))
        self.btn_undo = ttk.Button(btns, text="撤销上次操作", command=self.undo)
        self.btn_undo.pack(side="left", padx=(8, 0))

        # 状态栏
        self.status = tk.StringVar(value="请选择目标文件夹，然后点击「加载子文件夹」")
        ttk.Label(root, textvariable=self.status, padding=(12, 6), anchor="w").pack(
            fill="x", side="bottom")

    # ---------- 事件
    def browse(self):
        d = filedialog.askdirectory(title="选择包含子文件夹的父文件夹")
        if d:
            self.dir_var.set(d)
            self.load()

    def load(self):
        d = self.dir_var.get().strip()
        if not d:
            messagebox.showwarning("提示", "请先选择文件夹")
            return
        p = Path(d)
        if not p.is_dir():
            messagebox.showerror("错误", f"文件夹不存在：\n{d}")
            return
        try:
            self.folders = list_subfolders(p)
        except OSError as e:
            messagebox.showerror("错误", f"读取失败：{e}")
            return
        self.folders.sort(key=lambda x: natural_key(x.name))
        self.plan = []
        self.refresh_tree()
        self.status.set(f"共找到 {len(self.folders)} 个子文件夹（{p}）")

    def reload(self):
        d = self.dir_var.get().strip()
        if d and Path(d).is_dir():
            self.load()

    def refresh_tree(self):
        self.tree.delete(*self.tree.get_children())
        mapping = {f: n for f, n in self.plan}
        for f in self.folders:
            self.tree.insert("", "end", values=(f.name, mapping.get(f, "")))

    def _sort(self, folders, order):
        if order == "名称升序":
            return sorted(folders, key=lambda p: natural_key(p.name))
        if order == "名称降序":
            return sorted(folders, key=lambda p: natural_key(p.name), reverse=True)
        if order == "修改时间升序":
            return sorted(folders, key=lambda p: p.stat().st_mtime)
        if order == "修改时间降序":
            return sorted(folders, key=lambda p: p.stat().st_mtime, reverse=True)
        if order == "创建时间升序":
            return sorted(folders, key=lambda p: p.stat().st_ctime)
        return list(folders)

    def build_plan(self):
        if not self.folders:
            return None, ["请先加载包含子文件夹的文件夹"]

        idx = self.notebook.index(self.notebook.select())
        plan = []

        if idx == 0:
            prefix = self.prefix_var.get()
            suffix = self.suffix_var.get()
            try:
                start = int(self.start_var.get())
                step = int(self.step_var.get())
                digits = int(self.digits_var.get())
            except (tk.TclError, ValueError):
                return None, ["序号 / 步长 / 位数必须是整数"]
            if step < 0:
                return None, ["步长不能为负数"]
            digits = max(1, min(8, digits))
            ordered = self._sort(self.folders, self.order_var.get())
            for i, f in enumerate(ordered):
                num = start + i * step
                plan.append((f, f"{prefix}{num:0{digits}d}{suffix}"))
        else:
            find = self.find_var.get()
            repl = self.repl_var.get()
            if not find:
                return None, ["查找内容不能为空"]
            use_re = self.regex_var.get()
            case = self.case_var.get()
            for f in self.folders:
                if use_re:
                    try:
                        nn = re.sub(find, repl, f.name, flags=0 if case else re.IGNORECASE)
                    except re.error as e:
                        return None, [f"正则表达式错误：{e}"]
                else:
                    if case:
                        nn = f.name.replace(find, repl)
                    else:
                        nn = re.sub(re.escape(find), lambda m: repl, f.name, flags=re.IGNORECASE)
                plan.append((f, nn))

        errors = validate_plan([p[0] for p in plan], [p[1] for p in plan])
        return plan, errors

    def preview(self):
        plan, errors = self.build_plan()
        if plan is None:
            messagebox.showwarning("提示", "\n".join(errors))
            return
        self.plan = plan
        self.refresh_tree()
        changed = sum(1 for f, n in plan if f.name != n)
        if errors:
            self.status.set(f"预览完成，但有 {len(errors)} 个问题，无法执行")
            messagebox.showwarning("发现问题", "\n".join(errors[:12]) + ("\n..." if len(errors) > 12 else ""))
        else:
            self.status.set(f"预览完成：{changed} 个将被重命名，{len(plan) - changed} 个不变")

    def execute(self):
        if not self.plan:
            messagebox.showinfo("提示", "请先点击「生成预览」")
            return

        folders = [f for f, _ in self.plan]
        new_names = [n for _, n in self.plan]
        errors = validate_plan(folders, new_names)
        if errors:
            messagebox.showwarning("无法执行", "\n".join(errors[:12]))
            return

        changed = sum(1 for f, n in self.plan if f.name != n)
        if changed == 0:
            messagebox.showinfo("提示", "没有需要重命名的文件夹")
            return
        if not messagebox.askyesno("确认", f"将重命名 {changed} 个文件夹，是否继续？"):
            return

        records, errs = apply_rename(self.plan)
        if records:
            h = load_history()
            h.append({
                "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "records": records,
            })
            save_history(h)

        self.plan = []
        self.reload()
        self.refresh_undo_state()

        if errs:
            messagebox.showwarning("部分完成", "\n".join(errs[:12]))
        else:
            messagebox.showinfo("完成", f"已成功重命名 {len(records)} 个文件夹")

    def refresh_undo_state(self):
        self.btn_undo.configure(state="normal" if load_history() else "disabled")

    def undo(self):
        h = load_history()
        if not h:
            messagebox.showinfo("提示", "没有可撤销的操作")
            return
        last = h[-1]
        recs = last.get("records", [])
        if not recs:
            h.pop()
            save_history(h)
            self.refresh_undo_state()
            return
        if not messagebox.askyesno("确认", f"撤销 {last.get('time', '')} 的操作（{len(recs)} 个文件夹）？"):
            return

        errs = undo_records(recs)
        h.pop()
        save_history(h)
        self.refresh_undo_state()
        self.reload()

        if errs:
            messagebox.showwarning("部分完成", "\n".join(errs[:12]))
        else:
            messagebox.showinfo("完成", f"已恢复 {len(recs)} 个文件夹的原名称")


# ---------------------------------------------------------------- 入口

def main():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
