# 栖卷 · Atlas Desk

Windows 桌面端 AI 工作目录管理器。把散落在工程、工作稿和交付目录里的同一项目合并展示，打开项目就能查看进展、预览最新产物，并从指定位置继续使用 AI。

[下载 Windows x64 便携版](https://github.com/Tsuki-yb/atlas-desk/releases/latest/download/AtlasDesk-4.8-Windows-x64.zip) · [下载独立 MCP](https://github.com/Tsuki-yb/atlas-desk/releases/latest/download/AtlasDesk-MCP-4.8-Windows-x64.zip) · [所有版本与校验值](https://github.com/Tsuki-yb/atlas-desk/releases) · [MCP 接入说明](MCP.md)

![首次启动界面，使用示例工作目录](docs/welcome.png)

## 开始使用

1. 完整解压 Windows x64 便携包，双击 `AtlasDesk.exe`。保留同目录的 `_internal`，解压位置需要可写。
2. 在首次使用指引中选择推荐目录，或点「浏览文件夹」指定工作区。栖卷检查程序附近、常用位置与部分磁盘顶层目录名，优先推荐有 AI 登记或常见项目分区的文件夹。选择后才建立索引。
3. 现有目录可以保持原样。选择空目录时可勾选创建 `work`、`projects`、`deliverables`。下次自动打开上次的工作区。可以从左上角切换，也可以在「工作区设置 → 使用指引」重新识别。
4. 按 **Ctrl K** 搜索项目和产物，按 **F5** 刷新。进入项目详情查看进展、打开文件和所在文件夹，或将工程、产物与资源打包归档。

### 同一个项目，多个位置

```text
Workspace/
├─ projects/city-notes/          工程与源码
├─ work/city-notes/              工作稿和过程记录
└─ deliverables/city-notes/      报告与交付文件
```

自动扫描发现目录、文件和更新。AI 登记用稳定的项目编号关联名称不同的目录、产物和进展。可以按正式或临时项目、分类、标签、阶段、最近更新等筛选。已登记的产物可直接在项目页面验收。自动发现不代表目录内容一定由 AI 创作。

### MCP 与命令行

桌面版已经内置本地 MCP 服务，无需另装 Python 或独立 MCP 包。可从工作区根目录或 `work`、`projects`、`project` 下的具体目录启动已安装的 Codex 和 Claude Code。CLI 与账号由用户自己的电脑提供。独立服务使用 stdio，默认只读。配置、八个工具和请求示例见 [MCP.md](MCP.md)。

### 迁移与隐私

- 本地索引与偏好保存在程序旁的 `Data`。关闭后可以复制整个程序目录。原始项目、工作区登记记录和归档仍在原位置，需单独迁移。工作区路径改变后可能需要重新选择并重建索引。
- 固定路径启动可用 `AtlasDesk.exe --workspace "D:\Workspace"`。可用 `--data` 指定另一份独立索引。重新分发时请使用干净的原始 ZIP。
- 常规索引与预览在本地运行。调用外部 AI 客户端时遵循客户端的网络与账户设置。后台 AI 整理默认关闭。只在信任的工作区开启登记写入。
- 归档库只读已有的归档登记。外部归档可通过 `ATLAS_ARCHIVE_ROOT` 指定本机归档根目录，目录不可用时保留历史记录。

## 开发与验证

使用 Windows x64 和 Python 3.13。建议使用独立虚拟环境。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-win-build.txt
.\.venv\Scripts\python.exe -m unittest discover -v
.\.venv\Scripts\python.exe main.py
```

构建前请使用空的构建输出目录。以下命令生成桌面程序、独立服务和附带许可的两个发行包。

```powershell
.\.venv\Scripts\python.exe -m PyInstaller portable.spec
.\.venv\Scripts\python.exe tools/check_mcp.py dist/AtlasDesk/_internal/AtlasDeskMCP.exe dist/AtlasDesk-MCP.exe
.\.venv\Scripts\python.exe packaging/release.py
```

仅从源码使用登记服务时，安装 `requirements-mcp.txt` 即可。桌面界面位于 `ui/`，索引与识别逻辑见 `catalog.py`、`indexing.py` 和 `workspaces.py`。服务入口为 `mcp_server.py`，查询和登记实现位于 `registration_service.py`。

## 许可

栖卷第一方软件采用 [PolyForm Noncommercial License 1.0.0](LICENSE)。商业使用须另获授权。第三方组件适用各自的上游许可，详见 [第三方声明](THIRD_PARTY_NOTICES.md)。
