# 栖卷 MCP 登记服务

## 桌面版自动接入

打开栖卷并选择工作区，从顶栏选择启动位置，再启动 Codex 或 Claude Code。栖卷将本次工作区、语言、索引和登记权限交给内置的 `_internal/AtlasDeskMCP.exe`，仅对本次启动生效。客户端及登录信息由本机提供。

如果从终端独立启动客户端，在「AI 登记中心 → 连接配置」可复制当前机器的 TOML 或 JSON。移动软件、改变工作区或盘符后，请重新复制配置。已经存在同名服务时，请更新原来的条目，避免重复。

## 独立使用

解压 [独立的 Windows x64 包](https://github.com/Tsuki-yb/atlas-desk/releases/latest/download/AtlasDesk-MCP-4.8-Windows-x64.zip)。此版本不需要 Python、Qt 或桌面程序。MCP 使用标准输入输出，客户端负责启动和关闭进程。

下面以 `D:/Apps/AtlasDesk-MCP/AtlasDesk-MCP.exe` 和 `D:/Workspace` 为例。请按实际位置修改路径。服务默认只读，以下示例通过 `--write` 允许写入登记元数据。只需要查询时请去掉这个参数。

### Codex

在 [Codex 的 MCP 配置](https://developers.openai.com/codex/mcp/)中添加一个服务。

```toml
[mcp_servers.atlas-desk]
command = "D:/Apps/AtlasDesk-MCP/AtlasDesk-MCP.exe"
args = ["--workspace", "D:/Workspace", "--language", "zh", "--agent", "Codex", "--write"]
startup_timeout_sec = 30
```

### Claude Code

在受信任项目的 [Claude Code MCP 配置](https://code.claude.com/docs/en/mcp)中添加服务。

```json
{
  "mcpServers": {
    "atlas-desk": {
      "type": "stdio",
      "command": "D:/Apps/AtlasDesk-MCP/AtlasDesk-MCP.exe",
      "args": ["--workspace", "D:/Workspace", "--language", "zh", "--agent", "Claude Code", "--write"]
    }
  }
}
```

### 源码方式

使用 Python 3.13，在独立环境中执行 `python -m pip install -r requirements-mcp.txt`，将配置中的 `command` 改为该环境的 Python 解释器路径，在 `args` 最前面插入 `"-B", "D:/Apps/atlas-desk/mcp_server.py"`。保留同目录下的 Python 模块与 `project_portfolio.json`。

### 工作区与写入范围

- `--workspace` 接受工作区根目录，也可通过 `ATLAS_WORKSPACE` 提供。不能选整个磁盘、用户主目录、受保护目录或程序目录。服务不需要管理员权限。
- 中央登记使用已有的 `work` 分区，写入 `work/atlas-registry`。新建工作区时可以让桌面版创建标准分区。
- 从项目启动时，`--scope` 可指定工作区内的项目相对路径，例如 `projects/demo`。它用于定位本地登记区，在中央区不可写时可按现有权限使用项目的 `.atlas-registry`。它不限制工作区内的查询范围。
- 若要和便携桌面版共用索引元数据，请附加 `--index-dir D:/Apps/AtlasDesk/Data`。桌面版启动的会话已自动设置。服务只写登记元数据，不移动项目文件。请勿登记密钥或私人对话。
- 建议先查 `workspace_info` 核对工作区和 `writeEnabled`，用 `find_projects` 查找已有项目编号。需要时用 `preview_registration` 检查内容，完成后用 `register_work` 一次写入多个目录和验收产物。重试沿用相同的 `task_key`，可通过 `get_receipt` 核对批次。另有 `get_project`、`find_artifacts` 和 `register_progress`。

## 登记示例

假设工作区中已有 `projects/demo`、`deliverables/demo` 和文件 `deliverables/demo/report.pdf`。传给 `register_work` 的参数如下。

```json
{
  "request": {
    "project": "项目演示",
    "project_id": "atlas-demo",
    "locations": [
      {"path": "projects/demo", "kind": "code", "title": "演示工程"},
      {"path": "deliverables/demo", "kind": "out", "title": "演示交付",
       "artifacts": [{"path": "deliverables/demo/report.pdf", "title": "验收报告"}]}
    ],
    "progress": "已生成验收报告",
    "project_stage": "待验收",
    "task_key": "demo-report-v1"
  }
}
```
