# ai-year-report 项目约定

## 同步与仓库
- 同步方式：GitHub 同步（`https://github.com/carb-on-agent/ai-year-report`，远端 `origin`，当前默认私有，公开发布时切 Public）。
- 仅上传可复现代码、Skill 配置、测试与说明文档；严禁提交任何用户真实对话日志、生成的个人报告 HTML/JSON 或凭据。

## 技术约束
- 核心运行引擎必须基于 **Python 3.9+ 纯标准库**（零第三方 `pip` 依赖），确保任何开发者装完 Skill 或直接运行脚本零门槛启动。
- 全程 **Local-first（本地优先）**：硬统计与 HTML 渲染 100% 离线运行，不发起任何未授权网络请求。
- 代码风格遵循简洁直白、明确边界检查、必要中文注释，不静默吞错。

## 共享契约
- 所有数据源适配器、统计引擎、前端渲染器均严格遵守 `skills/ai-year-report/scripts/ai_year_report/schema.py` 定义的数据结构与字段名。
