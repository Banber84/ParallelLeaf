# ParallelLeaf

**自托管的中英双语电子书生成与阅读工具。**

上传英文 TXT、EPUB 或文本型 PDF，即可在网页上逐段对照阅读，或下载双语 EPUB 和横版 PDF。读原文时可以隐藏译文，遇到难句再打开中文。换一台设备登录，仍能从上次同步的段落继续读。

[快速开始](#快速开始) · [翻译自己的书](#翻译自己的书) · [v1.0.0 部署指南](docs/DEPLOYMENT.md) · [版本下载](https://github.com/Banber84/ParallelLeaf/releases) · [开发文档](#开发文档)

## 阅读效果

节选自仓库样书 [The Harbor Notebook](backend/tests/fixtures/harbor.txt) 第一章，使用[样书配套译文](backend/tests/fixtures/harbor-zh.json)。

| English | 简体中文 |
| --- | --- |
| At dawn the harbor was the color of slate. | 拂晓时分，港湾呈现出石板般的青灰色。 |
| A bell rang once beyond the empty pier. | 空旷的码头外，钟声响了一下。 |
| I opened my notebook and wrote down the tide. | 我打开笔记本，记下潮水的位置。 |

- **网页**支持双语、仅英文和仅中文。电脑上左右对照，手机上原文在上、译文在下。章节、段落和语言模式随账号同步。
- **EPUB** 可从目录跳转到各章。支持自适应布局的阅读器在宽屏上左右对照，窄屏或放大字号后上下排列。
- **PDF** 使用横向 A4 页面。英文在左，中文在右，每对段落从同一高度开始，方便打印和批注。

## 快速开始

示例配置**仅翻译仓库样书**，无需 DeepL 密钥或发信账号。

从源码启动需要 Git、Docker 和 Compose v2，首次构建需要联网。Linux x86-64 用户也可以[安装发行包](docs/DEPLOYMENT.md#安装发行包)。

### 1. 准备配置

```bash
git clone --branch main https://github.com/Banber84/ParallelLeaf.git
cd ParallelLeaf
cp -n .env.example .env
chmod 600 .env
```

在新建的 `.env` 中分别填写 `MYSQL_ROOT_PASSWORD` 和 `MYSQL_PASSWORD`。可运行两次 `openssl rand -hex 32` 生成两个不同的值。已有部署请先阅读[升级说明](docs/DEPLOYMENT.md#升级已有实例)，保留原有密码和数据卷。

### 2. 启动服务

```bash
docker compose config --quiet
docker compose up -d --build
docker compose ps -a
```

当 `migrate` 以状态码 `0` 退出、`db` 和 `api` 显示 `healthy`、`web` 和 `worker` 均在运行时，打开 [http://127.0.0.1:8080](http://127.0.0.1:8080)。

### 3. 试读第一本书

1. 注册账号。默认关闭邮件服务，注册页仍需填写邮箱。看到“账号已创建”后，点击“退出登录”，用刚注册的用户名和密码登录即可试读。
2. 在“新建任务”中选择 `backend/tests/fixtures/harbor.txt`。检查通过后，点击“创建任务”。关闭页面后，翻译会在后台继续。
3. 在“我的翻译”中打开已完成的任务，检查 3 章、9 段的中英对照，分别下载 EPUB 和 PDF。

<details>
<summary>只想查看导出效果？用本地 Worker 生成样书</summary>

安装 Python 3.12 和 uv 后，在源码根目录执行以下命令。这个流程无需启动 Web 服务或 MySQL。

```bash
cd backend
uv run --locked python -m worker tests/fixtures/harbor.txt \
  --translations tests/fixtures/harbor-zh.json --output runtime/worker-harbor
```

打开 `runtime/worker-harbor/` 下的 `book.epub` 和 `book.pdf`。更多选项见[本地 Worker](backend/README.md#从本地文件运行-worker)。

</details>

## 翻译自己的书

目前支持**英语译为简体中文**，单个文件默认上限为 **20 MiB**。

| 格式 | 原书要求 |
| --- | --- |
| TXT | 使用 UTF-8 编码，段落间留空行。 |
| EPUB | 包结构完整，能按阅读顺序提取正文。 |
| PDF | 使用可复制正文的简单单栏版式。扫描件需先做文字识别，加密文件需先解除密码保护。 |

在仓库根目录的 `.env` 中设置 `TRANSLATION_MODE=deepl`，并将有效的 DeepL API 密钥填入 `DEEPL_AUTH_KEY`。更新正在运行的 Worker 后即可上传其他书籍。

```bash
docker compose up -d --no-deps worker
docker compose logs --tail=20 worker
```

> DeepL 模式会将待翻译的正文片段发送给 DeepL，并消耗 API 额度。请确认你有权上传和翻译相关内容。密钥只需配置在服务端。

同一账号再次上传内容完全相同、格式和翻译方向一致的文件时，会打开已有任务。改名不会触发重新翻译。遇到可重试的错误，在原任务中重试即可复用已保存的译文和可用成品。

## 部署与数据

- **访问地址** `ALLOWED_ORIGIN` 应与浏览器地址的协议、主机和端口一致。对外提供服务时请配置 [HTTPS 和安全 Cookie](docs/DEPLOYMENT.md#访问地址与升级)。
- **账号找回** 可接入 [163 SMTP](docs/DEPLOYMENT.md#邮箱功能联调) 发送验证码。未绑定邮箱时可用安全问题找回密码，绑定后需要验证邮箱。
- **任务与备份** 回收站仅在当前浏览器生效，永久删除会同步到所有设备。备份时请同时保留 `mysql-data` 和 `books` 两个卷。停止服务可用 `docker compose down`，加 `-v` 会删除数据卷。
- **运行监控** 管理员可通过[只读接口或命令行表格](docs/DEPLOYMENT.md#阅读进度与管理员监控)查看 Worker 心跳、队列等待时间和失败原因。

## 开发文档

[Vue 前端](web/) 通过 `/api/v1` 访问 [FastAPI](backend/api/)。[Python Worker](backend/worker/) 从 MySQL 8.4 认领任务，分批保存译文并生成成品。API 和 Worker 共享存放原书与成品的私有目录。

| 想做什么 | 从这里开始 |
| --- | --- |
| 安装发行包或从源码部署 | [单机部署与升级](docs/DEPLOYMENT.md) |
| 本地开发、联调和运行测试 | [前端联调](docs/TECHNICAL_STANDARDS.md#本地联调) · [后端与 Worker](backend/README.md) · [检查清单](docs/TECHNICAL_STANDARDS.md#测试与提交前检查) |
| 核对功能边界与验收用例 | [产品需求](docs/PRD.md) |
| 查阅接口、任务状态和数据库结构 | [架构设计](docs/ARCHITECTURE.md) · [数据库迁移](backend/migrations/) |
| 参与贡献 | [提交说明](docs/CONTRIBUTING.md) · [文档与注释规范](docs/WRITING-GUIDE.md) |

## 许可证

[MIT](LICENSE)
