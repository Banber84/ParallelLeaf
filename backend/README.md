# ParallelLeaf 后端

当前 FastAPI 服务支持注册、会话、文件预检、创建任务和查询历史。账号、会话与任务保存在单进程内存中，重启服务会清空记录。已通过预检的原书保存在磁盘上。独立 Worker 可从本地文件运行。API 与 Worker 的 MySQL 任务交接尚待接入，因此通过 API 创建的任务会停留在排队状态。

## 本地启动

安装 Python 3.12 和 uv，在仓库根目录执行以下命令。已有本地配置时保留现有的 `.env`。

```bash
cd backend
uv sync --locked
cp -n .env.example .env
uv run uvicorn api.main:app --host 127.0.0.1 --port 8000
```

打开 [API 调试页面](http://127.0.0.1:8000/docs)。先注册并登录，再上传原书，将返回的 `upload_id` 提交到 `POST /api/v1/jobs`。首次受理返回 `202`，重复提交返回 `200` 和原任务 ID。

## 运行配置

[配置示例](.env.example)列出本地默认值。浏览器写请求的 `Origin` 必须与 `ALLOWED_ORIGIN` 完全一致，反向代理部署时填写浏览器访问的来源（协议、主机和可选端口）。省略该配置时按请求 URL 匹配。HTTPS 部署时设置 `COOKIE_SECURE=true`。

`STORAGE_ROOT` 相对于服务工作目录，也可填写私有卷的绝对路径。API 进程需要写权限，部署时将此目录放在静态资源目录之外。通过预检的原书保存在 `uploads/<用户 ID>/<上传 ID>.<格式>` 下。未使用的上传默认在 24 小时后失效，当前版本未自动清理到期原书。

单个文件的默认上限为 20 MiB，EPUB 展开预算为 64 MiB。单进程最多同时执行 4 次内容预检，包括等待在内默认限时 15 秒，超出预检时间或展开预算会返回 `503 FILE_CHECK_TIMEOUT`。

## 本地运行 Worker

在 `backend/` 下执行以下命令，用自编样书和固定译文走完解析、翻译和双格式导出。首次使用 uv 会按锁文件安装依赖。

```bash
uv run --locked python -m worker tests/fixtures/harbor.txt \
  --translations tests/fixtures/harbor-zh.json --output runtime/worker-harbor
```

成功后，任务目录中的 `book.epub` 包含可跳转的章节目录，`book.pdf` 按英文在上、中文在下排版。`job.json` 记录原书 SHA-256、翻译配置标记、有序章段、译文、进度、状态和成品摘要。任务目录包含原书内容，按私有运行数据保存。

- **实际翻译**。在服务环境或本地 `.env` 中设置 `DEEPL_AUTH_KEY`，省略 `--translations` 并为首次真实翻译指定新的空任务目录。Worker 通过 DeepL 官方 SDK 调用 `EN` 到 `ZH-HANS` 的文本翻译，每批最多 50 项，并为序列化请求设置 100 KiB 的文本预算。SDK 配置 20 秒超时和最多 2 次重试，额度用尽后结束本次执行。
- **正文解析**。TXT 接受 UTF-8 BOM 和空行分段，独立的 `Chapter 1 — 标题` 等章标题会开启新章。EPUB 按 `spine` 读取 XHTML 正文并识别标题。PDF 支持有文字层的简单单栏版式，根据文字块、页面边缘和跨页行文恢复顺序。没有可识别章标题时按一章处理。
- **任务续跑**。重新执行同一条命令即可恢复。Worker 校验原书和翻译配置，每批成功后原子更新本地检查点，同一任务中相同原文片段复用译文。成品经校验后独立发布，重新运行会按摘要复用已有成品。一个任务目录在同一时刻由一个进程写入。远端已经受理、本地检查点尚未保存的批次，意外中断后可能再次请求。
- **回归验证**。运行 `uv run --locked python run_tests.py --worker`，表格报告保存在仓库根目录下的 `_extra/test-reports/worker.md`。测试覆盖三格式英文输入、长段跨页、DeepL 调用参数、翻译中断和部分成品恢复。实际服务连通性需用已开通的 DeepL 密钥单独验证。

## 回归验证

在 `backend/` 下运行以下命令，终端会按场景列出每个检查点的预期值、实测值和结果。

```bash
uv run --locked python run_tests.py
```

每次运行都会更新仓库根目录下的 `_extra/test-reports/api-contract.md`，可作为课程报告的测试材料。失败报告附带 unittest 的断言差异或异常堆栈，命令返回非零退出码。需要查看原生逐用例输出时，运行 `uv run --locked python -m unittest discover -s tests -v`。测试使用临时目录保存原书，接口契约见[架构详细设计](../docs/ARCHITECTURE.md)。

在 Python 3.12 下实测，12 个请求并发确认同一上传时，1 个返回 `202`，11 个返回 `200`，任务 ID 相同。带 BOM 的 TXT、首张空白页后有文字的 PDF 和样书 EPUB 均成功保存，保存后的字节与输入一致。非法 UTF-8、缺失阅读顺序文件的 EPUB、无文字或需要密码的 PDF 均在上传阶段返回 `422`。超出展开预算、预检超时和模拟登记失败后，临时目录中均没有残留原书。
