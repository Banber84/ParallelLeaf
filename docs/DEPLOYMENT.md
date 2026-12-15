# 单机 Docker Compose 部署

本指南适用于安装了 Docker Engine 和 Compose v2 插件的单机环境。所有命令在仓库根目录执行。首次构建需要联网拉取镜像和锁文件中的依赖。根目录的配置示例使用 `TRANSLATION_MODE=fixture`，通过《The Harbor Notebook》的固定译文验证上传、预览和下载。

## 首次启动

1. 将[部署配置示例](../.env.example)复制到根目录，分别运行两次 `openssl rand -hex 32`，把两个结果填入 `MYSQL_ROOT_PASSWORD` 和 `MYSQL_PASSWORD`。MySQL 首次初始化数据卷时将使用这两个密码。后续轮换密码时需要同步修改数据库账号和部署配置。

   ```bash
   cp -n .env.example .env
   chmod 600 .env
   ```

2. 校验配置并启动服务。Nginx 提供构建后的 Vue 页面，并把同源的 `/api/v1/` 请求转给 FastAPI。MySQL 接受业务账号连接后，`migrate` 执行编号 SQL。迁移成功后 API 和 Worker 才会启动。Worker 从 MySQL 认领任务，一次处理一本书。

   ```bash
   docker compose config --quiet
   docker compose up -d --build
   docker compose ps -a
   ```

3. 打开 [ParallelLeaf 本机入口](http://127.0.0.1:8080)。预期 `migrate` 以状态码 0 退出，`db` 和 `api` 显示 healthy，`worker` 和 `web` 保持运行。若迁移失败，运行 `docker compose logs db migrate` 查看原因，修复后重新执行启动命令。

## 样书验收

1. 注册账号，上传[英文 TXT 样书](../backend/tests/fixtures/harbor.txt)，预检通过后创建任务。刷新详情页，等任务成功后核对中英段落，分别下载并打开 EPUB 和 PDF。固定词典仅覆盖这本样书的正文。
2. 执行 `docker compose down`，再执行 `docker compose up -d`。重新登录同一账号，确认原任务仍可预览和下载。MySQL 数据位于 `mysql-data` 卷，API 和 Worker 通过 `books` 卷共用 `/data/books`，其中保存原书和成品。两个卷都应保留，`down -v` 会删除这些数据。
3. 若任务停留在排队状态，执行 `docker compose logs --tail=100 worker api` 检查数据库连接和 Worker 进程。运行中的任务意外中断后，Worker 会扫描过期租约；页面显示可重试时，从原任务发起重试。

## 翻译其他电子书

在根目录 `.env` 设置 `TRANSLATION_MODE=deepl` 和有效的 `DEEPL_AUTH_KEY`，并确保 Worker 可访问 DeepL。密钥只传给 Worker。整套服务已运行时，使用以下命令更新 Worker。切回样书模式时改为 `TRANSLATION_MODE=fixture` 并再次更新。

升级时，未设置 `TRANSLATION_MODE` 的旧部署默认使用 DeepL。密钥为空时 Worker 在认领任务前退出。原先留空密钥进行离线验收的环境需要显式设置 `TRANSLATION_MODE=fixture`。使用 `docker compose logs --tail=20 worker` 确认启动模式。

```bash
docker compose config --quiet
docker compose up -d --no-deps worker
```

## 邮箱功能联调

升级先应用 `007_account_email.sql`。保持默认 `MAIL_MODE=disabled` 即可兼容原有部署，邮件写接口返回 `503 MAIL_DISABLED`。已有绑定的账号关闭发信后无法使用邮箱找回密码。

接入个人 163 邮箱时，按[后端投递说明](../backend/README.md#163-邮箱投递)将 `MAIL_MODE=smtp`、`EMAIL_CODE_SECRET`、`SMTP_USERNAME`、`SMTP_PASSWORD` 和 `SMTP_TIMEOUT_SECONDS` 写入**仓库根目录**的 `.env`。授权码与验证码密钥使用不同的值。Compose 只向 API 容器注入邮件配置，服务器需能访问 `smtp.163.com:465`。在仓库根目录运行以下命令更新服务并检查认证。

```bash
docker compose config --quiet
docker compose up -d --build api
docker compose exec api python -m api.smtp_mail
```

需验证真实投递时，可显式运行 `docker compose exec api python -m api.smtp_mail --send-to-self` 向发件邮箱自身发送一封邮件。避免在共享终端打印完整的 Compose 配置或授权码。

仅在隔离环境下可在根目录 `.env` 设置 `MAIL_MODE=fixture` 和独立的 `EMAIL_CODE_SECRET`（用 `openssl rand -hex 32` 生成）。公网环境不要使用模拟收件箱。模拟邮件只在当前 API 进程的内存中可读，重启后丢失。完整流程使用[进程内联调](../backend/README.md#模拟邮件联调)。

## 阅读进度与管理员监控

启动新版服务前确认 `migrate` 已应用或核对 `005_reading_progress.sql` 与 `006_worker_heartbeats.sql`。在旧设备上打开已有任务后，再用相同账号在第二台设备检查阅读位置和语言模式。历史任务无需重新翻译。

监控默认关闭。需要启用时，使用 `openssl rand -hex 32` 生成独立令牌，写入根目录 `.env` 的 `MONITOR_TOKEN`，重新创建 API 容器。Compose 只将令牌注入 API。请勿将令牌写入浏览器、网址或共享报告。

```bash
docker compose up -d --no-deps api
docker compose exec api python -m api.monitor
docker compose exec api python -m api.monitor --watch 5
```

第一条监控命令输出一次表格，第二条每 5 秒刷新。也可以通过 HTTPS 调用 `GET /api/v1/admin/monitor` 并在请求头传入 `Authorization: Bearer <MONITOR_TOKEN>`。将令牌清空后重新创建 API 容器即可关闭入口。监控故障不会停止翻译。

## 访问地址与升级

- **本机联调。** 默认仅在 `127.0.0.1:8080` 提供 HTTP。局域网演示时，将 `WEB_BIND` 改为服务器的局域网地址，`ALLOWED_ORIGIN` 填写浏览器实际访问的完整来源，例如 `http://192.168.1.20:8080`。修改端口时同步更新来源，不加末尾斜杠。
- **公网 HTTPS。** 在主机的 HTTPS 反向代理上配置证书并转发到 `127.0.0.1:8080`。在 `.env` 设置 `ALLOWED_ORIGIN=https://实际域名` 和 `COOKIE_SECURE=true`，然后重新执行启动命令。MySQL、API 和 Worker 仅通过容器网络通信。
- **宿主机连接 MySQL。** 在 [Compose 配置](../compose.yaml)的 `db` 服务中取消 `ports` 和下一行的注释，执行 `docker compose up -d --no-deps db`。客户端连接 `127.0.0.1:13306`，数据库和用户名均为 `parallel_leaf`，密码取根目录 `.env` 中的 `MYSQL_PASSWORD`。关闭映射时重新注释这两行并执行同一命令。
- **升级。** 等待正在处理的任务结束，停止服务并成组备份数据库卷和书籍卷，保留对应的应用版本。切换到目标版本后，重新执行构建与启动命令，检查迁移日志，并用历史任务验证预览和下载。如果需要回退且旧代码与新库结构不兼容，使用升级前的版本和配套备份恢复。

## 从 main 发布单机部署包

默认分支为 `develop`。准备发布时，创建以 `main` 为目标分支的合并请求。合并后等 `main` 的推送 CI 通过，再给该提交打标签。下面以 `ParallelLeaf-v0.3.0` 为例。

```bash
git fetch origin main
git tag -a ParallelLeaf-v0.3.0 origin/main -m "ParallelLeaf v0.3.0"
git push origin refs/tags/ParallelLeaf-v0.3.0
```

[Release 工作流](../.github/workflows/release.yml)接受 `ParallelLeaf-vX.Y.Z` 和 `vX.Y.Z` 两种数字版本标签，同一版本选用一种。标签指向的提交须包含该工作流，属于 `main` 历史且通过该分支的推送 CI。如果创建标签时 CI 还在运行，等 CI 通过后在 Actions 中重跑对应的 Release 任务。

工作流在独立环境中用样书验证上传、翻译、双语预览和两种成品下载。通过后，GitHub Release 会提供 `linux/amd64` 部署包和 SHA-256 校验文件。包内含 Web 与后端镜像、`compose.yaml`、`.env.example` 和 `harbor.txt`。目标主机需要本地已有 `mysql:8.4` 镜像，或能在首次启动时拉取它。

将两个附件下载到同一目录，在 Linux 主机上校验并解压。按[首次启动](#首次启动)第 1 步生成并填写两组数据库密码。

```bash
sha256sum -c ParallelLeaf-v0.3.0-linux-amd64.tar.gz.sha256
tar -xzf ParallelLeaf-v0.3.0-linux-amd64.tar.gz
cd ParallelLeaf-v0.3.0-linux-amd64
cp -n .env.example .env
chmod 600 .env
```

填好 `.env` 后导入镜像并启动服务。打开[本机入口](http://127.0.0.1:8080)，上传包内的 `harbor.txt` 即可验收。

```bash
docker load -i images.tar
docker compose up -d --no-build --wait --wait-timeout 180
```

## 测试环境自动部署

[Deploy staging 工作流](../.github/workflows/deploy-staging.yml)默认手动运行。等 `develop` 最新提交的推送 CI 通过后，在 GitHub 的 Actions → Deploy staging 中点击“Run workflow”，选择 `develop` 并确认。工作流会核对该提交的 CI 结果。若构建期间 `develop` 有新提交，工作流会跳过服务器更新。请等待新提交通过 CI 后重新运行。

需要恢复自动部署时，在 Settings → Secrets and variables → Actions → Variables 中将仓库变量 `STAGING_AUTO_DEPLOY` 设为 `true`。设为 `false` 或删除该变量即可恢复手动模式。手动模式下，CI 完成后触发的部署作业会显示为跳过。

1. 在目标 Linux 主机准备 Docker、Compose v2.24.4 或更新版本、Python 3、Bash、tar 和 curl，并确认主机能访问 GitHub Actions 的产物下载地址。创建部署账号和独立的测试目录，账号应能通过 SSH 登录、写入目录并操作 Docker。在目录中按[部署配置示例](../.env.example)建立 `.env`，填写两组测试数据库密码。如与其他环境共用主机，选择未被占用的 `WEB_PORT`。公网 HTTPS 沿用上文反向代理配置。

   首次部署前，在测试主机拉取或导入经过验证的 MySQL 8.4 镜像，并打上 `parallelleaf-staging-mysql:8.4-staging` 标签。数据库版本升级时，在备份后准备新镜像并更新测试环境的 `STAGING_MYSQL_IMAGE`。
2. 在 GitHub 仓库的 Settings → Environments 创建 `staging` 环境，添加下列变量和密钥。将专用部署公钥加入目标账号的 `authorized_keys`，从可信渠道获取并核对服务器主机公钥。

   | 类别 | 名称 | 用途 |
   | --- | --- | --- |
   | 变量 | `STAGING_SSH_HOST`、`STAGING_SSH_USER` | 测试主机地址和 SSH 登录用户。 |
   | 变量 | `STAGING_SSH_PORT` | SSH 端口，默认 `22`。 |
   | 变量 | `STAGING_DIRECTORY` | 部署目录的绝对路径，例如 `/srv/parallelleaf-staging`。该目录存放服务器自己的 `.env`。 |
   | 变量 | `STAGING_URL` | 在测试主机上可访问的站点来源，例如 `http://127.0.0.1:8080`。应与 `.env` 的 `ALLOWED_ORIGIN` 一致。启用安全 Cookie 时使用实际 HTTPS 地址。 |
   | 变量 | `STAGING_MYSQL_IMAGE` | 已加载到测试主机的 MySQL 镜像引用。默认使用 `parallelleaf-staging-mysql:8.4-staging`。 |
   | 变量 | `STAGING_KNOWN_HOSTS` | 通过可信渠道验证过的 SSH `known_hosts` 记录。非标准端口使用对应的 `[主机]:端口` 记录。 |
   | 密钥 | `STAGING_SSH_KEY` | 对应部署公钥的专用私钥，供 Actions 非交互登录。 |

   构建默认面向 `linux/amd64`。ARM64 主机在仓库级 Actions Variables 中设置 `STAGING_PLATFORM=linux/arm64`。如果主机只能从局域网访问，在局域网内为此部署作业配置专用的自托管 runner，并在仓库级变量 `STAGING_DEPLOY_RUNNER` 指定其标签。该 runner 需能使用 Docker、Bash、tar、gzip、SSH 客户端和 GitHub CLI，也需能访问构建所用的镜像仓库和依赖源。
3. 按本节开头的步骤触发部署。Runner 用提交 SHA 标记两个应用镜像，并将压缩镜像保存为保留一天的 Actions 产物。工作流先检查测试主机上已加载的 MySQL 镜像，再通过限时 HTTPS 链接下载和导入应用镜像并执行 Compose 更新。

[测试环境 Compose 配置](../compose.staging.yaml)使用独立项目名 `parallelleaf-staging` 和相应的数据卷，并关闭 MySQL 的宿主机端口映射。每次部署从服务器部署目录下的 `.env` 读取 `TRANSLATION_MODE` 和 `DEEPL_AUTH_KEY`，模式选择与单机部署一致。

每次部署通过 Web 入口注册新验收账号、创建一条样书任务，并验证双语预览和两个下载文件。使用 `deepl` 模式时，这次验收也会调用实际翻译接口。验收记录保存在测试数据库，成功部署的提交 SHA 记录在服务器部署目录的 `.deployed-sha`。启动或验收失败时，Actions 输出 Compose 状态和服务日志，数据库迁移后的回退仍需按上节的兼容性和备份要求处理。
