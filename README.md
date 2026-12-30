# 文件夹批量重命名工具

Windows 图形界面小工具：批量按顺序命名文件夹、批量查找替换文件夹名，支持预览、冲突检查和撤销。

## 功能

- **按顺序命名**：前缀 + 序号（可补零）+ 后缀，可设起始序号、步长、排序方式（名称/修改时间/创建时间，自然排序，`文件夹2` 排在 `文件夹10` 前）
- **查找替换**：普通文本替换 / 正则表达式替换，可选区分大小写
- **预览**：先看「原名称 → 新名称」再执行
- **冲突检查**：非法字符、Windows 保留名、重名、与已有文件夹冲突都会拦截
- **两阶段重命名**：支持 A→B、B→A 这类互换，不会互相覆盖
- **撤销上次操作**：记录保存在 `%USERPROFILE%\.folder_renamer_history.json`，最多保留最近 20 次

## 本地运行（可选）

```powershell
python folder_renamer.py
```

只需要 Python 3.8+ 自带的标准库（tkinter），不需要安装第三方包。

## 用 GitHub Actions 打包成 exe

1. 在 GitHub 新建一个仓库（Public 或 Private 都行）。
2. 把本文件夹里的内容上传到仓库根目录，保持目录结构：
   ```
   folder_renamer.py
   README.md
   .github/workflows/build.yml
   ```
   （注意 `.github` 是隐藏文件夹，上传时别漏掉。）
3. 推送后，仓库页面 **Actions** → 自动运行 **Build Windows EXE**。
4. 等它变绿，点进这次运行，页面底部 **Artifacts** 里下载 `FolderBatchRenamer-windows`，解压得到 `FolderBatchRenamer.exe`。
5. 想直接得到 Release 下载链接：在仓库 **Releases** → **Draft a new release**，Tag 填 `v1.0.0`，发布后工作流会把 exe 挂到 Release 里。
6. 也可以不用推送：Actions 页面左侧选 **Build Windows EXE** → **Run workflow** 手动触发。

## 使用说明

1. 点「浏览...」选择父文件夹（会自动加载里面的所有子文件夹）。
2. 选「按顺序命名」或「查找替换」选项卡，填好参数。
3. 点「生成预览」，确认列表里的新名称。
4. 点「执行重命名」。
5. 改错了就点「撤销上次操作」。
