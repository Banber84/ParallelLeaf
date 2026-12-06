# ParallelLeaf

ParallelLeaf 是一个面向语言学习者的双语电子书生成工具，也是软件工程课程设计项目。用户登录后可以上传英文电子书、预览中英对照、下载双语 EPUB 和 PDF，并在不同设备上找回个人翻译任务。

## 项目文档

| 文档 | 内容 |
| --- | --- |
| [单机 Docker Compose 部署](docs/DEPLOYMENT.md) | 启动 Vue、API、Worker 和 MySQL，使用样书验收或接入 DeepL |
| [交互原型与演示流程](docs/prototype/README.md) | 可直接在浏览器打开的响应式原型、示例成品和异常场景 |
| [产品需求文档（PRD）](docs/PRD.md) | 课设验收范围、用户流程、功能需求和验收用例 |
| [前端设计规划](docs/FRONTEND_PLAN.md) | 正式 Vue 页面的结构、布局、交互规则、接口分工和分阶段验收 |
| [架构详细设计](docs/ARCHITECTURE.md) | 时序图、任务状态图、ER 图、数据字典和 API 契约 |
| [课程题目与原始要求](docs/DESCRIPTION.md) | 课程题目和早期方案，部分内容可能已过时。当前产品需求与验收范围以 PRD 为准。 |
| [技术规范](docs/TECHNICAL_STANDARDS.md) | 目录与命名、前后端开发、数据库设计、测试检查和运行配置约定 |
| [文档与注释编写规范](docs/WRITING-GUIDE.md) | Markdown 结构、中英文排版、用户提示、Python 注释和文档字符串 |
| [提交说明](docs/CONTRIBUTING.md) | Git 提交格式、提交类型和 AI 辅助提交标记 |

## 课设验收范围

- 用户可注册、登录，并在不同设备上查看自己的翻译任务。
- 支持 TXT、EPUB 和具有文字层且版式简单的 PDF，完成英译中并显示任务进度。
- 用户可预览中英对照，并分别下载 EPUB 和 PDF。

## 技术架构

| 组件 | 技术 | 职责 |
| --- | --- | --- |
| Web 前端 | Vue | 提供注册、登录、上传、个人历史、进度查询、双语预览和下载界面 |
| 后端接口 | FastAPI | 管理账号和个人任务，提供上传、状态、预览、重试和下载接口 |
| 后台处理 | Python Worker | 解析电子书、分段翻译、更新任务状态并生成 EPUB 和 PDF |
| 数据库 | MySQL | 保存账号、书籍和章节信息、任务状态、段落译文及成品记录 |

## 开发状态

FastAPI 和独立 Worker 已通过 MySQL 交接任务。后端支持注册登录、文件预检、个人历史、双语预览和 EPUB、PDF 下载。服务重启后可继续查询原任务，失败任务可复用已有译文和可用成品。Compose 构建并提供 `web/` 中的 Vue 前端。

本地建库、迁移、启动及回归命令见[后端说明](backend/README.md)，实施范围和验收用例见[数据库功能规划](docs/DATABASE_PLAN.md)。

## 许可证

本项目采用 [MIT 许可证](LICENSE)。
