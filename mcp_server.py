"""Atlas Desk local stdio MCP server. Metadata-only project management."""
from __future__ import annotations

import argparse
import os
import sys
from contextlib import redirect_stdout
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field

from registration_service import RegistrationService


class Artifact(BaseModel):
    model_config = ConfigDict(extra='forbid')
    path: str = Field(description='工作区内实际存在的文件或目录，可用相对路径或工作区内绝对路径。')
    title: str | None = Field(default=None, description='用户可识别的中文或系统语言名称。')


class Location(BaseModel):
    model_config = ConfigDict(extra='forbid')
    path: str
    title: str | None = None
    kind: str | None = Field(default=None, description='code 工程 / work 过程 / out 成果 / asset 资源；省略时按已有登记和分区识别。')
    summary: str | None = None
    detail: str | None = None
    stage: str | None = Field(default=None, description='目录自身阶段，见 workspace_info。')
    tags: str | None = None
    archive_default: bool | None = None
    artifacts: list[Artifact] | None = Field(default=None, description='本次实际产物，默认与以前登记合并；省略表示保持已有清单。')
    replace_artifacts: bool = Field(default=False, description='仅在明确需要替换现有清单时为 true，并提供完整 artifacts。')


class WorkRegistration(BaseModel):
    model_config = ConfigDict(extra='forbid')
    project: str = Field(description='已有项目名称或稳定 ID。新项目提供明确名称，工具自动生成 ID。')
    locations: list[Location] = Field(min_length=1, max_length=40)
    project_id: str | None = Field(default=None, description='已有项目 ID（优先用查询结果）；新项目可省略。')
    progress: str | None = Field(default=None, max_length=800, description='本次真实完成内容、验证结果。')
    project_stage: str | None = Field(default=None, description='进行中、待验收、已完成、已暂停或受阻。')
    next_step: str | None = Field(default=None, max_length=300, description='下一步；空字符串明确清除，省略保持原值。')
    nature: str | None = Field(default=None, description='正式或临时。')
    tags: list[str] | None = Field(default=None, description='1 到 6 个项目分类标签。')
    category: str | None = Field(default=None, description='主业务分类名称或 ID，见 workspace_info。')
    parent_id: str | None = Field(default=None, description='已有父项目 ID 或 series: 系列 ID。空字符串表示独立项目。')
    evidence: str | None = Field(default=None, max_length=400, description='事实依据，避免凭据、对话正文。')
    task_key: str | None = Field(default=None, max_length=160, description='稳定的任务标识，重试时沿用。未提供时按登记内容幂等。')


def settings_info():
    parser = argparse.ArgumentParser(description='栖卷本地 MCP')
    default = os.getenv('ATLAS_WORKSPACE') or None
    parser.add_argument('--workspace', required=not default, default=default, type=Path)
    parser.add_argument('--language', default='zh')
    parser.add_argument('--index-dir', type=Path)
    parser.add_argument('--scope', default='')
    parser.add_argument('--write', action='store_true')
    parser.add_argument('--agent', default='AI')
    return parser.parse_args()


def make_server(service: RegistrationService):
    server = FastMCP('atlas-desk', instructions=(
        '栖卷 Atlas Desk 项目登记工具。查询已登记项目后沿用 projectId，'
        '任务完成时使用 register_work 一次登记所有本次实际工程位置、成果和进展。'
        '默认合并原有产物，重试使用相同 task_key；返回回执即已登记，勿再手写同一登记文件。'
        '只能登记当前工作区真实路径，禁止记录凭据和私密对话。归档位置只读。'
    ))
    read = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
    write = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False)

    @server.tool(annotations=read)
    def workspace_info() -> dict:
        """读取当前登记工作区、项目分类、系列、阶段和写入状态。"""
        return service.workspace_info()

    @server.tool(annotations=read)
    def find_projects(query: str = '', category: str = '', include_archived: bool = True,
                      limit: int = 20) -> dict:
        """按中英文名称、标签或目录查找项目，返回已有 projectId 与关联位置。"""
        return service.find_projects(query, category, include_archived, limit)

    @server.tool(annotations=read)
    def get_project(project: str) -> dict:
        """通过项目 ID 或准确名称查看关联目录、成果、归档位置、分类和最近进展。"""
        return service.get_project(project)

    @server.tool(annotations=read)
    def find_artifacts(query: str = '', project: str = '', limit: int = 30) -> dict:
        """按名称、路径、项目查询已登记产物。历史归档返回原位置，不读取文件正文。"""
        return service.find_artifacts(query, project, limit)

    @server.tool(annotations=read)
    def preview_registration(request: WorkRegistration) -> dict:
        """预检项目身份、路径、归属、分类、产物合并和批次编号，无写入。日常可信登记可直接提交。"""
        return service.preview(**request.model_dump(exclude_none=True))

    @server.tool(annotations=write)
    def register_work(request: WorkRegistration) -> dict:
        """原子新增本次工作登记，关联多个目录和成果，更新一次项目进展。返回可查询的回执。"""
        return service.commit(**request.model_dump(exclude_none=True))

    @server.tool(annotations=write)
    def register_progress(project: str, progress: str, project_stage: str | None = None,
                          next_step: str | None = None, task_key: str | None = None) -> dict:
        """为现有在用项目登记一条进展，沿用原有身份和成果清单。"""
        info = service.get_project(project)
        locations = info['locations']
        if not locations:
            raise ValueError('该项目只有历史归档位置，请在实际新建立的工作目录完成后登记。')
        lead = next((item for item in locations if item['kind'] in ('code', 'work')), locations[0])
        return service.commit(info['name'], [{'path': lead['path'], 'title': lead['title']}],
                              project_id=info['projectId'], progress=progress,
                              project_stage=project_stage, next_step=next_step, task_key=task_key)

    @server.tool(annotations=read)
    def get_receipt(batch_id: str) -> dict:
        """用登记批次编号核对写入结果。重试前可先查询，避免重复记录。"""
        return service.receipt(batch_id)

    return server


def main():
    config = settings_info()
    service = RegistrationService(config.workspace, language=config.language, index_dir=config.index_dir,
                                  scope=config.scope, allow_write=config.write, agent=config.agent)
    server = make_server(service)
    if getattr(sys, 'frozen', False):
        # The SDK wraps and closes stdout.buffer. Keep the bootloader's stream open for its final flush.
        with os.fdopen(os.dup(sys.stdout.fileno()), 'w', encoding='utf-8') as stream, redirect_stdout(stream):
            server.run(transport='stdio')
    else:
        server.run(transport='stdio')


if __name__ == '__main__':
    main()
