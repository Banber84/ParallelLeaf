# ParallelLeaf 后端

FastAPI 将账号、会话、预检记录和个人任务保存在 MySQL 8.4。独立 Worker 认领任务，按批保存译文、生成并登记 EPUB 和 PDF。API 按当前账号返回进度、双语预览和成品。原书与成品保存在两个进程共用的私有目录。

本页说明如何单独运行后端、联调前端和执行回归测试。整套应用的安装与升级见[单机部署指南](../docs/DEPLOYMENT.md)。仅需生成样书成品时，可直接[从本地文件运行 Worker](#从本地文件运行-worker)。

## 建库与启动

1. 启动 MySQL 8.4。在新的本机开发环境中，使用数据库管理员执行以下 SQL。将生成的密码写入后端本地配置。

   ```sql
   CREATE DATABASE parallel_leaf CHARACTER SET utf8mb4;
   CREATE USER 'parallel_leaf'@'localhost' IDENTIFIED BY RANDOM PASSWORD;
   GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, REFERENCES
       ON parallel_leaf.* TO 'parallel_leaf'@'localhost';
   ```

2. 安装 Python 3.12 和 uv，在仓库根目录执行以下命令。在 `backend/.env` 填写 `MYSQL_PASSWORD`，使用已有数据库时同时填写对应的主机、库名和用户名。

   ```bash
   cd backend
   uv sync --locked --group dev
   cp -n .env.example .env
   ```

   API、Worker 和测试脚本都从 `backend/.env` 加载本地配置，进程环境变量优先。仓库根目录的 `.env` 只供 Compose 使用。从仓库根目录运行测试也无需复制部署配置。

3. 在 `backend/` 执行迁移并启动 API。迁移命令会打印已应用或已核对的文件名，版本和摘要保存在 `schema_migrations`。初次在空库执行，之后可在有数据的同一库重复运行。迁移进程需要能读取已有原书，以便为旧任务补齐摘要。

   ```bash
   uv run --locked python -m migrate
   uv run --locked uvicorn api.main:app --host 127.0.0.1 --port 8000
   ```

4. 打开第二个终端，进入同一个 `backend/` 目录。以下命令持续处理数据库任务，使用仓库样书的固定译文，适合离线验收。处理其他英文原书时设置 `TRANSLATION_MODE=deepl` 和 `DEEPL_AUTH_KEY`，省略 `--translations`。加 `--once` 可只扫描一次并最多处理一本书。

   ```bash
   uv run --locked python -m worker.database_worker --translations tests/fixtures/harbor-zh.json
   ```

5. 打开 [API 调试页面](http://127.0.0.1:8000/docs)，注册并登录，上传[英文 TXT 样书](tests/fixtures/harbor.txt)。将返回的 `upload_id` 提交到 `POST /api/v1/jobs`。首次受理返回 `202`，重复提交返回 `200` 和原任务 ID。任务成功后，用同一会话访问预览和两个下载接口。

升级时先执行 `uv run --locked python -m migrate` 应用尚未执行的编号 SQL，再启动新版 API、Worker 和前端。[迁移脚本](migrations/)依次建立账号、任务、文件摘要、阅读进度、进程心跳和邮箱验证等表。已有任务、译文和成品继续可用，旧浏览器的阅读位置在首次打开对应任务时同步。

## 163 邮箱投递

确认已应用 `007_account_email.sql`。登录[网易 163 邮箱](https://mail.163.com/)，在设置中开启 IMAP/SMTP 或 POP3/SMTP 服务，获取客户端授权码。使用专用的个人 `@163.com` 地址。设置步骤可参考[网易邮箱授权码说明](https://consumer.huawei.com/cn/support/content/zh-cn00406699/)。

在 `backend/.env` 填写以下配置。用 `openssl rand -hex 32` 生成一次独立的 `EMAIL_CODE_SECRET`，已有密钥可以沿用。`SMTP_PASSWORD` 填客户端授权码，请勿填写网页登录密码。不要把真实配置加入 Git。

```dotenv
MAIL_MODE=smtp
EMAIL_CODE_SECRET=
SMTP_USERNAME=
SMTP_PASSWORD=
SMTP_TIMEOUT_SECONDS=10
```

在 `backend/` 运行以下命令验证连接和登录。该命令不发送邮件，也不读写业务数据库。

```bash
uv run --locked python -m api.smtp_mail
```

需要测试收件时，执行 `uv run --locked python -m api.smtp_mail --send-to-self`。此命令会向发件账号自身发送一封测试邮件。服务器接受后仍需核对收件箱或垃圾邮件。认证失败时检查服务开关、账号和授权码。连接失败时检查本机到 `smtp.163.com:465` 的出站网络、系统时间和可信根证书。

修改配置后重启 API。用测试账号登录，在“账号管理”中选择“绑定邮箱”，输入当前密码和收件箱中的验证码。换绑时需分别验证原邮箱和新邮箱。绑定后停用安全问题找回，关闭发信不会解除绑定。完整流程见[邮箱接口约定](../docs/ARCHITECTURE.md#邮箱验证与账号找回)。

## 模拟邮件联调

升级时先运行 `uv sync --locked --group dev` 和 `uv run --locked python -m migrate`。`007_account_email.sql` 增加邮箱绑定、验证码和发送限流表。已有账号无需填写邮箱。邮件默认关闭，未绑定账号继续使用安全问题。

在安装了 MySQL 8.4 的机器上，进入 `backend/` 执行以下命令即可从旧库升级开始跑完整的邮箱流程，无需修改本地配置或提供 SMTP 授权码。

```bash
uv run --locked python run_tests.py
uv run --locked python run_tests.py --mysql
```

第二条命令使用临时 MySQL。查看 `_extra/test-reports/mysql.md` 中的表格，或参考[邮箱集成用例](tests/test_mysql_email.py)单步调试。用例在同一个 Python 进程中通过 HTTPX 请求真实的 FastAPI 应用，再通过 `app.state.mailer.receive("Reader@example.com")` 取出模拟邮件。按实际投递地址匹配，读后移除，最多保留 100 封，10 分钟后不可读。不同应用实例的收件箱互相隔离。不要将邮件正文打印到日志或报告。

如需在独立测试库自行调试，在 `backend/.env` 设置 `MAIL_MODE=fixture`，将 `openssl rand -hex 32` 生成的独立随机值写入 `EMAIL_CODE_SECRET`。模拟服务不连接外部邮箱，没有 HTTP 读信接口。验证码、绑定与会话撤销仍写入测试库。绑定后原安全问题改密和找回均不可用，即使关闭模拟服务也不会自动解绑。请使用专用测试账号。请求格式见[邮箱验证与账号找回](../docs/ARCHITECTURE.md#邮箱验证与账号找回)。

## 管理员监控

在 `backend/.env` 设置 `MONITOR_TOKEN` 并重启 API。建议使用 `openssl rand -hex 32` 生成随机值，留空时默认关闭监控接口。使用以下命令从本机查询，只读取一次时省略 `--watch 5`。

```bash
uv run --locked python -m api.monitor --port 8000 --watch 5
```

命令行使用环境配置的令牌请求 `GET /api/v1/admin/monitor`。表格列出排队与运行数量、最长等待时间、失败原因、Worker 心跳及文件登记量。上次处理耗时包含解析、翻译和导出阶段。心跳超时与任务租约分别判断。使用 Ctrl+C 结束持续刷新。容器中的用法见[部署说明](../docs/DEPLOYMENT.md)。

## 文件查重与翻译输入

上传分块写盘时同时计算 SHA-256。每次预检有独立的上传编号。创建任务时按账号、文件格式、语言方向和摘要复用原任务。未关联任务的重复上传仍按预检有效期清理。上线时先运行 `python -m migrate`，迁移进程需要能读取 API 使用的原书卷。旧任务原书缺失时保留历史和成品，恢复原书后重跑迁移可补齐摘要。

Worker 只把含拉丁字母的文本片段送译。英文数字、常用标点与重音字母随上下文保留，纯数字、中文、其他文字和表情在原位置回填。此规则按字符区分书写系统，同样使用拉丁字母的其他语言仍可能送译。

## 运行配置

[配置示例](.env.example)列出本地默认值。浏览器写请求的 `Origin` 必须与 `ALLOWED_ORIGIN` 完全一致，反向代理部署时填写浏览器访问的来源（协议、主机和可选端口）。省略该配置时按请求 URL 匹配。HTTPS 部署时设置 `COOKIE_SECURE=true`。

`STORAGE_ROOT` 相对于服务工作目录，也可填写私有卷的绝对路径。API 进程需要写权限，部署时将此目录放在静态资源目录之外。通过预检的原书保存在 `uploads/<用户 ID>/<上传 ID>.<格式>` 下。未使用的上传默认在 24 小时后失效，Worker 轮询时清理未关联任务的到期原书。成品按任务和认领令牌写入独立目录，数据库登记可下载文件的相对路径。分开部署 API 与 Worker 时，将同一持久卷挂载到各进程的 `STORAGE_ROOT`。

单个文件的默认上限为 20 MiB，EPUB 展开预算为 64 MiB。单进程最多同时执行 4 次内容预检，包括等待在内默认限时 15 秒，超出预检时间或展开预算会返回 `503 FILE_CHECK_TIMEOUT`。

数据库 Worker 默认每 2 秒轮询，租约有效期为 90 秒，运行期间每隔三分之一租期续租。租约到期后，Worker 将原任务标为可重试。已保存的整段译文和通过校验的成品可复用。跨批长段在完整译文入库前中断时，该段需要重新翻译。

数据库 Worker 在每次送译前校验认领令牌并续租，包括混排文本拆出的后续批次和等待后的自动重试。任务已删除或租约已失效时，Worker 停止送译。已经发出的请求无法撤回，仍可能消耗翻译额度。

提交结果未知或进程突然中断时，已发布文件可能暂时没有数据库引用。停止所有 API 和 Worker 后，在使用同一数据库和私有卷的 `backend/` 运行 `uv run --locked python -m worker.maintenance`，核对列出的孤立文件。保持停写，确认后可加 `--delete` 清理。

## 从本地文件运行 Worker

在 `backend/` 下执行以下命令，用自编样书和固定译文走完解析、翻译和双格式导出。首次使用 uv 会按锁文件安装依赖。

```bash
uv run --locked python -m worker tests/fixtures/harbor.txt \
  --translations tests/fixtures/harbor-zh.json --output runtime/worker-harbor
```

成功后，任务目录中的 `book.epub` 按章组织正文并提供目录。英文与译文按段分组，短段尽量同页。支持网格布局的阅读器在栏宽充足时左右对照，窄屏或放大字号后上下对照。`book.pdf` 采用横向 A4 排版，每组段落左侧为英文、右侧为中文。`job.json` 记录原书 SHA-256、翻译配置标记、有序章段、译文、进度、状态和成品摘要。任务目录包含原书内容，按私有运行数据保存。

- **模式选择**。数据库和本地 Worker 都优先使用 `--translations` 指定的词典。省略该参数时，`TRANSLATION_MODE=fixture` 使用内置样书词典，`TRANSLATION_MODE=deepl` 使用实际翻译服务。未设置模式时默认使用 `deepl`，密钥为空时在认领任务前退出。
- **实际翻译**。在服务环境或 `backend/.env` 中设置 `DEEPL_AUTH_KEY`，选用 `deepl` 模式并为首次真实翻译指定新的空任务目录。Worker 通过 DeepL 官方 SDK 调用 `EN` 到 `ZH-HANS` 的文本翻译，每批最多 50 项，并为序列化请求设置 100 KiB 的文本预算。SDK 的超时时间为 20 秒，内部自动重试已关闭。遇到限流、超时或暂时性服务错误时，Worker 分别等待 1 秒和 2 秒，最多重试当前请求 2 次。鉴权失败或额度用尽时直接结束本次执行。
- **正文解析**。TXT 接受 UTF-8 BOM 和空行分段，独立的 `Chapter 1 — 标题` 等章标题会开启新章。EPUB 按 `spine` 读取 XHTML 正文并识别标题。PDF 支持有文字层的简单单栏版式，根据文字块、页面边缘和跨页行文恢复顺序。没有可识别章标题时按一章处理。
- **任务续跑**。重新执行同一条命令即可恢复。Worker 校验原书和翻译配置，每批成功后原子更新本地检查点，同一任务中相同原文片段复用译文。成品经校验后独立发布，重新运行会按摘要复用已有成品。一个任务目录在同一时刻由一个进程写入。远端已经受理、本地检查点尚未保存的批次，意外中断后可能再次请求。
- **回归验证**。运行 `uv run --locked python run_tests.py --worker`，表格报告保存在仓库根目录下的 `_extra/test-reports/worker.md`。测试覆盖三格式英文输入、长段跨页、DeepL 调用参数、翻译中断和部分成品恢复。实际服务连通性需用已开通的 DeepL 密钥单独验证。

## 回归验证

在 `backend/` 下运行以下命令，终端会按场景列出每个检查点的预期值、实测值和结果。

```bash
uv run --locked python run_tests.py
```

脚本将表格报告写入仓库根目录下的 `_extra/test-reports/api-contract.md`。失败报告附带 unittest 的断言差异或异常堆栈，命令返回非零退出码。`run_tests.py` 在写入报告和打印到终端前会隐藏数据库密码、DeepL 密钥和校验异常的输入值。需要查看原生逐用例输出时，运行 `uv run --locked python -m unittest discover -s tests -v`。测试使用临时目录保存原书，接口契约见[架构详细设计](../docs/ARCHITECTURE.md)。

在 Python 3.12 下实测，12 个请求并发确认同一上传时，1 个返回 `202`，11 个返回 `200`，任务 ID 相同。带 BOM 的 TXT、首张空白页后有文字的 PDF 和样书 EPUB 均成功保存，保存后的字节与输入一致。非法 UTF-8、缺失阅读顺序文件的 EPUB、无文字或需要密码的 PDF 均在上传阶段返回 `422`。超出展开预算、预检超时和模拟登记失败后，临时目录中均没有残留原书。

### 真实 MySQL 集成测试

安装 MySQL 8.4 服务端后，在仓库根目录运行以下命令。脚本会从 `PATH` 或 Homebrew 的 `mysql@8.4` 安装目录查找 `mysqld`。

```bash
uv run --project backend --locked --group dev python backend/run_tests.py --mysql
```

脚本启动仅监听本机 Unix 套接字的临时实例，自动发现 `backend/tests/test_mysql*.py` 中的用例，执行结束后关闭实例并清理数据。每次更新仓库根目录下的 `_extra/test-reports/mysql.md`，包含实际数据库版本、逐项结果和耗时。全部用例通过时退出码为 0，启动失败、用例失败、跳过或未发现用例时返回非零。

如需复用已配置的独立测试实例，填写 `MYSQL_*` 连接参数。测试账号需要能连接指定库，并能创建和删除测试生成的 `pl_test_*` 随机库。在 `backend/` 运行以下命令执行完整后端回归。

```bash
PL_TEST_MYSQL=1 uv run --locked --group dev python -m unittest discover -s tests -v
```

数据库用例覆盖迁移复跑、并发确认、账号隔离、服务重启、租约竞争和中断恢复。端到端用例将同一份英文样书制成 TXT、EPUB、PDF，逐段核对预览、EPUB 目录及正文和 PDF 文字层。
