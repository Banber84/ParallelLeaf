# ParallelLeaf 架构详细设计

本设计覆盖账号会话、文件预检、后台英译中、双语预览、双格式下载和跨设备找回。Vue 通过同域 `/api/v1` 访问 FastAPI。FastAPI 负责鉴权、文件预检、任务受理和查询，独立 Python Worker 负责正文解析、翻译和生成成品。两者使用同一 MySQL 和私有持久卷。产品范围和验收用例见 [PRD](PRD.md)。

课设环境采用单机部署，Worker 初始一次处理一个任务。MySQL 任务表保存排队状态和处理权。账号使用区分大小写的用户名和密码。上传大小和文件保留期限待确认。

Vue 在浏览器本地保存外观和界面语言偏好，分别使用 `parallelleaf.theme` 和 `parallelleaf.locale`。首次使用默认浅色和简体中文。界面语言只控制页面显示，创建任务仍提交英译中的语言参数。

## 时序图

### 正常流程

```mermaid
sequenceDiagram
    actor B as 浏览器
    participant A as FastAPI
    participant D as MySQL
    participant S as 私有持久卷
    participant W as Python Worker
    participant T as 翻译服务

    B->>A: POST /auth/login
    A->>D: 校验账号并创建会话
    A-->>B: 200 并设置 Cookie
    B->>A: 选文件后 POST /job-uploads
    A->>D: 校验会话
    A->>S: 流式暂存原书并按格式预检
    break 文件预检失败
        A->>S: 清理临时文件
        A-->>B: 返回原因，保持创建按钮禁用
    end
    A->>D: 写入已通过预检的上传记录
    A-->>B: 201 和 upload_id，允许创建任务
    B->>A: POST /jobs 提交 upload_id 和语言方向
    A->>D: 校验会话、归属和有效期，插入 pending 任务
    A-->>B: 202 和 job_id
    par Worker 处理任务
        W->>D: 短事务认领任务并写入运行租约
        W->>S: 读取原书
        W->>D: 保存有序章节和段落
        loop 分批翻译
            W->>T: 提交带段落 ID 的原文
            T-->>W: 返回对应译文
            W->>D: 按段落 ID 写入有效译文
        end
        W->>S: 生成并检查 EPUB 和 PDF
        W->>D: 分别登记成品，两种就绪后标记 succeeded
    and 页面查看进度
        loop 任务处于排队或处理中
            B->>A: GET /jobs/{job_id}
            A->>D: 校验会话和归属，读取状态与段数
            A-->>B: 200 和当前进度
        end
    end
    B->>A: GET /jobs/{job_id}/preview
    A->>D: 校验归属并查询原译文
    A-->>B: 200 和双语段落
    loop 分别下载 EPUB 和 PDF
        B->>A: GET /jobs/{job_id}/download，指定 format
        A->>D: 校验归属并查询请求格式的成品
        A->>S: 读取私有成品
        A-->>B: 200 和文件
    end
    Note over B,A: 换设备后用同一账号登录，从 GET /jobs 找回原任务
```

### PDF 失败后重试原任务

```mermaid
sequenceDiagram
    actor B as 浏览器
    participant A as FastAPI
    participant D as MySQL
    participant W as Python Worker
    participant S as 私有持久卷

    Note over D,S: 原译文已保存，EPUB 已写入并登记
    W->>S: 尝试生成 PDF
    S-->>W: PDF 写入失败
    W->>D: 标记 failed 和 EXPORT_FAILED，释放租约
    B->>A: GET /jobs/{job_id}
    A->>D: 校验会话和归属，查询失败原因
    A-->>B: 200，返回失败阶段和 retryable
    B->>A: POST /jobs/{job_id}/retry
    A->>D: 校验归属，将可重试的失败任务改为 pending
    A-->>B: 202，返回原 job_id
    W->>D: 重新认领，读取段落和已有 EPUB 记录
    W->>S: 确认 EPUB 可用，生成并检查 PDF
    W->>D: 登记 PDF，两种成品就绪后标记 succeeded
    B->>A: GET /jobs/{job_id}
    A->>D: 校验归属并查询状态
    A-->>B: 200，返回两个可下载的格式
```

## 文件预检与任务受理

用户通过文件选择、拖拽或粘贴指定文件后，Vue 立即显示“检查中”。页面先拦截空文件和不支持的扩展名，再将文件交给 FastAPI 检查大小和内容。更换文件时取消前一次请求并清除其结果。即使旧请求晚于新请求返回，界面也只展示当前文件的结果。

| 文件 | 预检规则 | 错误提示 |
| --- | --- | --- |
| TXT | 用 `utf-8-sig` 和严格错误模式逐块解码整个文件，允许 UTF-8 BOM。检查非法字节、NUL 字符和纯空白正文。 | “TXT 编码不受支持，请另存为 UTF-8 后重新选择。”或“TXT 没有正文，请选择包含正文的文件。” |
| PDF | 检查文件是否可打开及是否需要密码。逐页尝试提取文字，跳过空白、纯页码等内容。可提取有效文字时通过，遍历完所有页且没有可用文字时报告缺少可提取文字。封面或前几页为图片的文件仍需检查后续页面。 | “PDF 未检测到可提取文字，请选择可复制正文的 PDF。”或“PDF 需要密码，请选择可直接打开的版本。” |
| EPUB | 检查 ZIP 容器、`META-INF/container.xml`、包文档及阅读顺序引用是否可读。 | “EPUB 文件损坏或缺少必要结构，请重新导出后选择。” |

预检限制文件大小、解析时间和解压资源。超时或超过检查预算时返回独立错误，提示重试或选择较小的文件。Worker 在正式解析时核对正文内容和章节顺序。 [Python 编码器](https://docs.python.org/3/library/codecs.html#encodings.utf_8_sig) · [pypdf 文字提取](https://pypdf.readthedocs.io/en/stable/user/extract-text.html)

预检通过后，FastAPI 保存原书与上传记录并返回 `upload_id`。Vue 此时启用“创建任务”。`POST /jobs` 只提交上传 ID 和语言参数，复用已保存的原书。FastAPI 在同一事务中锁定本人上传记录。已有任务时返回该任务。首次创建时检查有效期，再写入 `pending` 任务。未使用的上传按照部署配置到期，由清理过程用同一记录锁确认没有关联任务，删除上传记录后再清理文件。已关联任务的原书遵循任务的保留规则。

## 任务状态与恢复

```mermaid
stateDiagram-v2
    [*] --> pending: 用已预检文件创建任务
    pending --> running: Worker 认领
    running --> succeeded: 两种成品就绪
    running --> failed: 处理失败或租约过期
    failed --> pending: 本人请求重试且允许重试
```

| 状态 | 条件与行为 |
| --- | --- |
| `pending` | 原书已保存，等待认领。首次提交时 `stage` 为 `null`，任务重试时保留上次阶段。 |
| `running` | Worker 持有有效租约。`stage` 为 `parsing`、`translating` 或 `exporting`。 |
| `failed` | 保存失败阶段、错误码和是否允许重试，释放租约。缺少文字层或无正文时提示换文件。 |
| `succeeded` | 原译文完整，EPUB 和 PDF 均已生成、校验并登记。开放预览和下载。 |

1. **认领与续租**。Worker 在短事务中按 `created_at, id` 选取 `pending` 任务，用 `SELECT … FOR UPDATE SKIP LOCKED` 认领，写入本次 `claim_token` 和 `lease_expires_at` 后提交。首次认领同时将阶段设为 `parsing`。翻译调用和文件生成在事务外执行。运行期间续租，完成或失败时清空令牌和租约。保存段落、登记成品和提交状态前，在同一写入事务内锁定任务并校验租约及令牌。Worker 在启动时及运行期间定期检查过期任务，将仍然过期的 `running` 任务记为 `failed`，错误码为 `WORKER_INTERRUPTED`。这时用户可以从原任务重试。 [MySQL 锁定读取](https://dev.mysql.com/doc/refman/8.4/en/innodb-locking-reads.html)
2. **解析与翻译**。将归一化后的章节和段落一次提交，并在同一事务推进阶段。恢复时，可复用已提交的章节和段落。过滤混排文本后，Worker 在每次送译前校验令牌并续租，包括同一段拆出的后续批次和自动重试。检查事务提交后才调用翻译服务。每批翻译按段落 ID 校验返回结果，只补写 `target_text` 为空的段落。进度从数据库计算，`target_text` 非空的段落计为已完成。
3. **成品登记**。每种成品先写到当前执行实例的临时路径，完成校验后在同一文件系统内移到独立的最终路径，再登记到数据库。同一任务和格式只有一条已登记记录。重试时验证已登记文件是否可用，仅生成缺失或不可用的格式。最后一个成品的登记和任务成功状态在同一事务内提交。
4. **重复请求**。重试接口在数据库中按账号、任务 ID、`failed` 状态和可重试标记条件更新。首次请求将任务改为 `pending` 并清空旧错误。并发到达的重复请求返回 `409`，页面重新查询当前状态。

上传和导出的存储键都由服务端生成。确认数据库事务已回滚且文件无引用后，清理本次写入的文件。提交结果未知或进程异常时，由维护流程在确认无数据库引用且对应写入已结束后清理。

## 数据库设计

使用 MySQL 8.4 的 InnoDB 和 `utf8mb4`。时间字段用 `DATETIME(6)` 保存 UTC 时间，接口返回带 `Z` 的时间字符串。上传 ID 和任务 ID 由 API 分别生成 UUID，对应 `upload_id` 和 `job_id`。书名可从原书提取，缺省时显示上传文件名。

### ER 图

```mermaid
erDiagram
    USERS ||--o| ACCOUNT_PROFILES : 填写
    USERS ||--o| ACCOUNT_RECOVERY : 配置
    USERS ||--o| USER_EMAILS : 绑定
    USERS ||--o{ EMAIL_VERIFICATIONS : 验证
    USERS ||--o{ USER_SESSIONS : 创建
    USERS ||--o{ JOB_UPLOADS : 上传
    USERS ||--o{ TRANSLATION_JOBS : 拥有
    JOB_UPLOADS ||--o| UPLOAD_DIGESTS : 校验
    JOB_UPLOADS ||--o| TRANSLATION_JOBS : 提交
    TRANSLATION_JOBS ||--o{ JOB_CHAPTERS : 包含
    JOB_CHAPTERS ||--o{ JOB_PARAGRAPHS : 包含
    TRANSLATION_JOBS ||--o{ JOB_ARTIFACTS : 生成
    TRANSLATION_JOBS ||--o| READING_PROGRESS : 续读

    SCHEMA_MIGRATIONS {
        varchar name PK
        char checksum
        datetime applied_at
    }
    USERS {
        bigint id PK
        varchar username UK
        varchar password_hash
    }
    ACCOUNT_PROFILES {
        bigint user_id PK, FK
        varchar nickname
        varchar bio
    }
    ACCOUNT_RECOVERY {
        bigint user_id PK, FK
        varchar answers_hash
        tinyint failures
        datetime blocked_until
    }
    USER_EMAILS {
        bigint user_id PK, FK
        varchar email
        varchar normalized_email UK
        datetime verified_at
    }
    EMAIL_VERIFICATIONS {
        bigint user_id PK, FK
        varchar purpose PK
        varchar email
        binary code_hash
        tinyint attempts
        datetime expires_at
    }
    EMAIL_SEND_LIMITS {
        binary scope_hash PK
        json sent_at
        datetime expires_at
    }
    USER_SESSIONS {
        binary token_hash PK
        bigint user_id FK
        datetime expires_at
        datetime revoked_at
    }
    JOB_UPLOADS {
        char id PK
        bigint user_id FK
        varchar source_storage_key UK
        varchar input_format
        datetime expires_at
    }
    UPLOAD_DIGESTS {
        char upload_id PK, FK
        binary sha256
    }
    TRANSLATION_JOBS {
        char id PK
        bigint user_id FK
        char upload_id UK, FK
        varchar status
        varchar stage
        binary claim_token
        datetime lease_expires_at
    }
    JOB_CHAPTERS {
        bigint id PK
        char job_id FK
        int chapter_order
        varchar title
    }
    JOB_PARAGRAPHS {
        bigint id PK
        bigint chapter_id FK
        int paragraph_order
        longtext source_text
        longtext target_text
    }
    JOB_ARTIFACTS {
        char job_id PK, FK
        varchar format PK
        varchar storage_key UK
        bigint size_bytes
    }
    READING_PROGRESS {
        char job_id PK, FK
        int chapter_order
        int paragraph_order
        varchar language
        int version
        datetime updated_at
    }
    WORKER_HEARTBEATS {
        char worker_id PK
        varchar translation_mode
        varchar state
        datetime started_at
        datetime last_seen_at
        bigint last_run_ms
    }
```

### 数据字典

除标为可空的字段外，各字段均为 `NOT NULL`。`BIGINT UNSIGNED` 自增主键用于账号、章节和段落。上传 ID、任务 ID 及对应外键使用 `CHAR(36)`，引用列与被引用列使用相同的字符集和排序规则。章节和段落序号从 1 开始。

| 表 | 字段与默认值 | 写入者及更新时间 |
| --- | --- | --- |
| `users` 账号 | `id BIGINT UNSIGNED`，`username VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin`，`password_hash VARCHAR(255)`，`created_at DATETIME(6)`。用户名按原始大小写写入唯一列。 | FastAPI 在注册时写入。 |
| `account_profiles` 个人资料 | `user_id BIGINT UNSIGNED` 主键及外键，无默认值。`nickname VARCHAR(64)` 和 `bio VARCHAR(300)` 默认空字符串。三列均不可空。 | 首次保存时创建，随后按账号覆盖。尚未保存资料的账号读取为空字符串，注销时级联删除。 |
| `account_recovery` 找回资料 | `user_id BIGINT UNSIGNED` 主键及外键、`answers_hash VARCHAR(255)` 均无默认值。`failures TINYINT UNSIGNED` 默认 0。`blocked_until DATETIME(6)` 可空，默认 NULL。 | 注册时与账号一起创建。找回时更新次数与冷却时间。 |
| `user_emails` 已验证邮箱 | 所有列不可空。`user_id BIGINT UNSIGNED` 为主键兼外键，`email VARCHAR(254)` 保存实际收件地址，均无默认值。`normalized_email VARCHAR(254)` 自动生成全小写唯一键，`verified_at DATETIME(6)` 默认为当前时间。 | API 验证通过后绑定，换绑时覆盖并刷新时间。解绑时删除，注销时级联删除。 |
| `email_verifications` 待验证凭据 | 所有列不可空。外键 `user_id BIGINT UNSIGNED` 与 `purpose VARCHAR(24)` 组成主键。`email VARCHAR(254)`、`code_hash BINARY(32)`、`expires_at DATETIME(6)` 和主键均无默认值。`attempts TINYINT UNSIGNED` 默认 0。 | 申请时写入或覆盖，校验错误时递增。变更绑定或密码时在同一事务删除该账号所有验证码，注销时级联删除。 |
| `email_send_limits` 发送频率 | 所有列不可空，无默认值。主键 `scope_hash BINARY(32)` 是来源或邮箱的带密钥摘要，`sent_at JSON` 保存窗口内的 Unix 秒时间戳数组，`expires_at DATETIME(6)` 标记窗口到期。 | 请求发信时锁定并更新。与账号无外键关联。后续发信前按到期时间分批清除过期凭据和限流记录。 |
| `user_sessions` 登录会话 | `token_hash BINARY(32)`，`user_id BIGINT UNSIGNED`，`created_at`、`expires_at`、`revoked_at`。`revoked_at` 可空，空值表示尚未撤销。 | FastAPI 登录时创建，退出时撤销。 |
| `upload_digests` 原书摘要 | `upload_id CHAR(36)` 主键及外键，`sha256 BINARY(32)` 有普通索引。两列不可空，无默认值。 | 上传通过预检时与原书记录一起登记，旧上传由迁移从共享卷补录，删除上传时级联清理。 |
| `job_uploads` 已预检上传 | `id CHAR(36)`，`user_id BIGINT UNSIGNED`，`original_filename VARCHAR(255)`，`source_storage_key VARCHAR(255)`，`input_format VARCHAR(4)`，`size_bytes BIGINT UNSIGNED`，`created_at`，`expires_at`。`expires_at` 用于限制首次创建任务的时间。 | FastAPI 在检查通过且原书保存后创建。清理过程移除已到期且未使用的上传。 |
| `translation_jobs` 翻译任务 | `id CHAR(36)`，`user_id BIGINT UNSIGNED`，`upload_id CHAR(36)`，`book_title VARCHAR(255)` 可空，`source_lang`、`target_lang` 为 `VARCHAR(16)`。 | FastAPI 使用通过预检的上传 ID 创建，Worker 解析后可补写 `book_title`。 |
| `translation_jobs` 状态与租约 | `status VARCHAR(10)` 默认 `pending`，`stage VARCHAR(12)`、`failure_code VARCHAR(40)`、`claim_token BINARY(16)`、`lease_expires_at` 可空，`failure_retryable BOOLEAN` 默认 `FALSE`。`created_at`、`updated_at` 记录创建及最近更新时间。 | Worker 认领、续租并记录阶段和结果。FastAPI 受理重试时重新排队。 |
| `job_chapters` 章节 | `id BIGINT UNSIGNED`，`job_id CHAR(36)`，`chapter_order INT UNSIGNED`，`title VARCHAR(255)`。缺少章名时生成“第 N 章”。 | Worker 解析后写入。 |
| `job_paragraphs` 双语段落 | `id BIGINT UNSIGNED`，`chapter_id BIGINT UNSIGNED`，`paragraph_order INT UNSIGNED`，`source_text LONGTEXT`，`target_text LONGTEXT` 可空。 | Worker 解析时写原文，翻译批次完成后写译文。 |
| `job_artifacts` 导出成品 | `job_id CHAR(36)`，`format VARCHAR(4)`，`storage_key VARCHAR(255)`，`size_bytes BIGINT UNSIGNED`，`created_at DATETIME(6)`。 | Worker 完成文件校验后登记，重建同一格式时更新该记录。 |
| [`reading_progress`](../backend/migrations/005_reading_progress.sql) 阅读进度 | `job_id CHAR(36)` 主外键，`chapter_order`、`paragraph_order` 为 `INT UNSIGNED`，`language VARCHAR(4)`，前四列无默认值。`version INT UNSIGNED` 默认 1，`updated_at DATETIME(6)` 默认当前时间，更新时自动刷新。 | API 首次保存时创建，按任务归属隔离，每次保存版本加 1。永久删除任务或注销账号时随任务级联删除。 |
| [`worker_heartbeats`](../backend/migrations/006_worker_heartbeats.sql) 进程心跳 | `worker_id CHAR(36)` 主键，`translation_mode VARCHAR(16)`、`state VARCHAR(12)`，前三列无默认值。`started_at`、`last_seen_at` 为 `DATETIME(6)`，默认当前时间。`last_run_ms BIGINT UNSIGNED` 可空，默认 `NULL`。 | 数据库 Worker 启动时生成进程 UUID，定时及状态变化时更新。本轮进程首次处理完任务前没有上次耗时。不关联读者或任务。 |
| `schema_migrations` 迁移记录 | `name VARCHAR(128)` 主键，`checksum CHAR(64)`，`applied_at DATETIME(6)` 默认当前时间。三列均不可空。 | 迁移入口在每个编号 SQL 全部执行后登记文件名及 SHA-256，再次执行时核对摘要。 |

原书允许上传 20 MiB 的 TXT。为支持超过 16 MiB 的单段，原译文字段使用 `LONGTEXT`。业务表与列的默认值和注释见[首版迁移](../backend/migrations/001_initial.sql)、[账号找回迁移](../backend/migrations/002_account_recovery.sql)和[个人资料迁移](../backend/migrations/003_account_profiles.sql)。数据库连接按 UTC 写入，创建时间默认当前时间，任务更新时间随更新自动写入。

### 约束和索引

| 用途 | 约束或索引 |
| --- | --- |
| 账号与文件唯一性 | `users(username)`、`job_uploads(source_storage_key)`、`job_artifacts(storage_key)` 均唯一。 |
| 进度与进程心跳 | `reading_progress(job_id)` 唯一，保存时通过章段唯一索引校验位置。`worker_heartbeats(last_seen_at)` 用于筛选和清理过期心跳。 |
| 上传只能创建一次任务 | `translation_jobs(upload_id)` 唯一。任务以 `(upload_id, user_id)` 引用 `job_uploads(id, user_id)` 的唯一索引，确保上传和任务归同一账号。 |
| 上传清理 | 按 `job_uploads(expires_at)` 查找到期记录，检查是否有关联任务。 |
| 章段顺序与重复写入 | `UNIQUE(job_id, chapter_order)` 和 `UNIQUE(chapter_id, paragraph_order)`。读取时按两级序号排序。 |
| 成品唯一性 | `job_artifacts` 用 `(job_id, format)` 作复合主键。`format` 只允许 `epub`、`pdf`。 |
| 个人历史 | `translation_jobs(user_id, created_at, id)`。同一时间创建时按 ID 排定顺序。 |
| 排队与过期租约扫描 | `translation_jobs(status, created_at, id)` 和 `translation_jobs(status, lease_expires_at)`。 |
| 会话查询与清理 | 按 `token_hash` 查会话，为 `user_id` 和 `expires_at` 建索引。 |

所有外键按 ER 图建立。数据库用约束限制状态、阶段、输入格式和成品格式的取值，要求 `running` 任务具有阶段、令牌和租约，`failed` 任务具有错误码。跨表规则由服务层在事务内检查，包括成功任务必须具备两种成品记录。成品路径只保存相对于持久卷的存储键。建表迁移应给表和字段加注释。 [技术规范](TECHNICAL_STANDARDS.md) · [MySQL CHECK 约束](https://dev.mysql.com/doc/refman/8.4/en/create-table-check-constraints.html)

`users.username` 使用 `ascii_bin` 比较。数据库查重、唯一索引和登录查询都按大小写精确匹配。例如 `Reader01` 与 `reader01` 对应不同的 `user_id`。 [MySQL ASCII 排序规则](https://dev.mysql.com/doc/refman/8.4/en/charset-we-sets.html) · [MySQL 二进制排序规则](https://dev.mysql.com/doc/refman/8.4/en/charset-binary-collations.html)

## API 设计

本节接口路径均以 `/api/v1` 为前缀。JSON 字段使用 `snake_case`。账号 ID 在 JSON 中用十进制字符串表示，任务 ID 用 UUID 字符串表示。

### 注册字段校验

| 字段 | 注册规则 | 失败提示 |
| --- | --- | --- |
| `username` | 注册时对原始输入做全串匹配，模式为 `[A-Za-z][!-~]{0,63}`。首字母之后允许 ASCII 可见字符（U+0021 至 U+007E），空白字符均触发错误。存储时保留大小写。 | “用户名须以英文字母开头，长度为 1–64 个字符，可使用英文字母、数字和半角符号，不能包含空格。” |
| `password` | 至少各含一个 `A–Z`、`a–z` 和 `0–9` 范围内的字符。特殊符号可选，按用户输入的原始字符串计算密码哈希。 | “密码需同时包含大写字母、小写字母和数字。” |

注册页在浏览器内核对两次密码输入，匹配后提交用户名和密码。Vue 在提交前提示格式问题，FastAPI 在写入前执行相同校验。已有账号继续使用原用户名登录。登录按原始大小写查询用户名，并使用原始密码验证哈希。注册接口捕获数据库用户名唯一约束冲突，返回 `409 USERNAME_TAKEN`。

安全问题顺序固定为喜欢的书、想去的虚构地点、喜欢的故事角色。每项答案去除首尾空白后长 1–128 个字符，保留大小写。服务端把有序答案编码为 JSON 数组，使用 Argon2id 随机加盐保存整组摘要。按账号加锁验证，连续五次失败后冷却十五分钟。用户名未知、旧账号未设题、答案错误和冷却中均返回相同错误。重置成功时在同一事务中更新密码、清空失败计数并撤销此账号已有会话。旧账号继续用原密码登录。

注销时锁定当前账号并核对密码，在同一事务中移除个人资料、安全问题摘要、会话、上传和任务及其章段与成品记录。事务提交后清理原书文件及本人各任务的成品目录。进程中断或磁盘异常遗留的文件由已有的停写巡检清理。

### 邮箱验证与账号找回

- 注册页先校验必填邮箱，依次调用 `/auth/register` 和 `/auth/login`，再用当前会话申请并确认邮箱绑定。邮箱不写入注册请求。创建账号与绑定分两次提交，绑定失败时可在原账号上重试。账号管理按 `/auth/me/email` 返回的状态选择改密方式，邮箱改密和登录页找回共用 `/auth/email/reset-password`。
- `007_account_email.sql` 仅增加表。已有账号默认未绑定，继续按安全问题找回。绑定后，原 `POST /auth/reset-password` 与 `POST /auth/me/password` 返回 `400 RECOVERY_FAILED`，即使邮件开关关闭也不能绕过验证。解绑后可重新使用安全问题。注册、登录、资料、会话响应保持原字段。
- 用 `email-validator` 校验单个地址，移除首尾空白，域名转换为 ASCII，不允许显示名或国际化邮箱本地部分。按完整地址小写判重，不合并点号或加号别名。找回时仅投递到数据库内已验证的原地址。
- 申请和确认绑定变更时都需当前会话及密码。`action` 为 `bind`、`change` 或 `unbind`。绑定和换绑传目标 `email`，解绑省略。原邮箱由服务端确定。确认时 `code` 填目标邮箱验证码，解绑时填原邮箱验证码。仅换绑同时要求 `old_code`。变更后通知原邮箱。
- 用途为 `bind`、`change_old`、`change_new`、`unbind` 和 `reset_password`。验证码是 6 位数字字符串，有效期 10 分钟。按账号、用途、实际地址及验证码计算 HMAC-SHA256。重发覆盖同用途记录，错误 5 次后失效。锁定账号后校验，失败次数保留，成功后随业务写入一起消费。邮件重置后所有会话失效并发送通知。
- 每个邮箱 60 秒内最多 1 封，每小时 5 封，每天 15 封。每个来源 IP 每小时 20 封。按申请的地址数占用额度，换绑占两封。公开申请使用 FastAPI 后台任务，先返回空响应，未知地址或超限时不投递。来源取 ASGI 客户端地址，反向代理未传递可信客户端地址时可能共享额度。
- `MAIL_MODE` 默认 `disabled`。仅在隔离测试使用 `fixture`，邮件保留在当前进程内，不向浏览器公开验证码。详见[后端联调说明](../backend/README.md#模拟邮件联调)。
- `smtp` 模式使用[个人 163 邮箱配置](../backend/README.md#163-邮箱投递)。API 在数据库事务提交后通过 `smtp.163.com:465` 建立独立 TLS 连接，核验证书与主机名。使用完整发件地址和客户端授权码认证，发送 UTF-8 纯文本邮件。`SMTP_TIMEOUT_SECONDS` 限制每次套接字操作，默认 10 秒，范围 1–30 秒。
- 绑定类验证码同步投递，任一封失败时撤销本批匹配的凭据，保留频率限制。已登录的申请方收到 `503 MAIL_DELIVERY_FAILED`。公开找回仍统一返回 `202`，投递失败时撤销对应重置码。密码重置及邮箱变更通知在响应后发送，投递失败不影响已完成的操作。后台任务仅在当前 API 进程运行，不持久化、不自动重发。

向 `POST /api/v1/auth/me/email/code` 发送以下 JSON 申请绑定，确认时在相同字段上增加 `code` 并提交至 `PUT /api/v1/auth/me/email`。

```json
{"action":"bind","email":"reader@example.com","password":"Example123"}
```

### 会话与授权

- 登录成功后返回 `pl_session` Cookie，生产环境设置 `HttpOnly`、`Secure`、`SameSite=Lax` 和 `Path=/`。Cookie 保存随机会话令牌，数据库仅保存令牌的 SHA-256 摘要。密码字段保存 Argon2id 哈希。
- 对来自浏览器的写请求校验 `Origin` 与部署站点同源。任务接口先验证会话，再按 `job_id` 和当前 `user_id` 一起查询任务。无有效会话返回 `401`，其他账号的任务与不存在的任务都返回 `404`。
- 每台设备登录后各有独立的会话。同账号的任务列表来自服务端。退出时撤销当前会话并清除对应 Cookie。

### 接口清单

| 方法与路径 | 请求 | 成功响应 |
| --- | --- | --- |
| `POST /auth/register` | JSON `username`、`password`、`answers`（固定题序的三个字符串）。 | `201`，`{user_id, username, nickname, bio}`。注册后可使用该账号登录。 |
| `POST /auth/reset-password` | JSON `username`、`answers`、`new_password`。 | 成功返回 `204`，找回失败返回 `400 RECOVERY_FAILED`。 |
| `POST /auth/login` | JSON `username`、`password`。 | `200`，`{user_id, username, nickname, bio}`，设置会话 Cookie。 |
| `PUT /auth/me/profile` | 当前会话，JSON `nickname`、`bio`。 | `200`，返回更新后的用户信息。两个字段去除首尾空白，可传空串清除。 |
| `POST /auth/me/password` | 当前会话，JSON `answers`、`new_password`。 | `204`，撤销全部会话并清除当前 Cookie。与找回密码共用失败次数和冷却时间。 |
| `DELETE /auth/me` | 当前会话，JSON `password`。 | `204`，永久删除本人账号并清除 Cookie。密码错误返回 `400 INVALID_CURRENT_PASSWORD`。 |
| `GET /auth/me/email` | 当前会话。 | `200`，例如 `{"enabled":true,"masked_email":"r***@example.com"}`。未绑定时地址为 `null`。 |
| `POST /auth/me/email/code` | 当前会话，JSON `action`、`password` 和按操作提供的 `email`。 | `202` 空响应。 |
| `PUT /auth/me/email` | 当前会话，申请字段加 `code`，换绑还需 `old_code`。 | `204`，更新绑定关系。 |
| `POST /auth/email/reset-password/code` | JSON `email`。 | `202`，向已绑定地址发送重置验证码。 |
| `POST /auth/email/reset-password` | JSON `email`、`code`、`new_password`。 | `204`，撤销全部会话。 |
| `POST /auth/email/username` | JSON `email`。 | `202`，仅在邮件中返回原用户名。 |
| `POST /auth/logout` | 当前会话 Cookie。 | `204`，撤销当前会话并清除 Cookie。 |
| `GET /auth/me` | 当前会话 Cookie。 | `200`，`{user_id, username, nickname, bio}`。用于页面恢复登录状态。 |
| `POST /job-uploads` | `multipart/form-data`，字段为 `file`。 | `201`，`{upload_id, original_filename, input_format, expires_at}`。 |
| `POST /jobs` | JSON `upload_id`、`source_lang=en`、`target_lang=zh`。 | 首次返回 `202` 和 `pending`。重复确认同一上传，或同账号、同格式、同语言方向的有效上传命中原文件 SHA-256 时，返回 `200` 和原任务的当前状态。两者均返回 `{job_id, status}`。 |
| `GET /jobs` | 可选 `cursor`、`limit`。 | `200`，`{items, next_cursor, total}`。每项含 `job_id`、`display_title`、`source_lang`、`target_lang`、`created_at` 和 `status`。 |
| `GET /jobs/{job_id}` | 路径中的任务 ID。 | `200`，任务详情、阶段、段落进度、失败信息和可下载格式。 |
| `DELETE /jobs/{job_id}` | 当前会话，无请求体。 | 任一状态均可删除。成功返回 `204` 空响应。未登录返回 `401`，不存在、已删除或属于其他账号均返回 `404 JOB_NOT_FOUND`。事务内移除该任务、章段、成品登记和关联上传，提交后清理文件。运行中的 Worker 后续写入失去租约，已发出的翻译请求可能仍消耗额度。 |
| `GET /jobs/{job_id}/preview` | 可选 `chapter_order`、`page`、`page_size`。 | `200`，`{chapters, chapter_order, page, page_size, total_paragraphs, paragraphs}`。 |
| `GET /jobs/{job_id}/reading-progress` | 当前会话，任务须成功。 | `200`，首次阅读为 `null`，已有记录时返回 `{chapter_order, paragraph_order, language, version, updated_at}`。 |
| `PUT /jobs/{job_id}/reading-progress` | JSON `chapter_order`、`paragraph_order`、`language`、`version`。 | `200`，返回保存后的位置、新版本和服务器时间。 |
| `GET /admin/monitor` | 管理员请求头 `Authorization: Bearer <MONITOR_TOKEN>`。 | `200`，返回 `{sampled_at, workers, queue, failures, upload_bytes, artifact_bytes}`，响应禁止缓存。 |
| `POST /jobs/{job_id}/retry` | 路径中的原任务 ID。 | `202`，`{job_id, status}`，沿用原任务 ID。 |
| `GET /jobs/{job_id}/download` | 必填查询参数 `format`，取 `epub` 或 `pdf`。 | `200`，文件流，设置对应的 `Content-Type` 和 `Content-Disposition: attachment`。 |

- 文件预检用 HTTP 错误返回原因，页面在文件选择区直接显示。未使用的上传超过 `expires_at` 后，页面提示重新检查或选择文件。`POST /jobs` 只引用已检查的上传。 [FastAPI 表单与文件](https://fastapi.tiangolo.com/tutorial/request-forms-and-files/)
- 历史按 `created_at DESC, id DESC` 返回，默认每页 20 条，`limit` 最大 100。`cursor` 为服务端生成的分页标记，包含上一页末项的排序信息。末页返回 `next_cursor: null`。
- `total` 是当前账号的任务总数，包含所有状态，按本次查询时的记录统计，不受 `cursor` 和 `limit` 影响。没有任务时返回整数 `0`。删除任务后，下一次查询的总数不再包含该任务。
- 预览默认选择第一章，从第 1 页开始。`page_size` 默认 50、最大 100，`total_paragraphs` 为当前章段数。`chapters` 每项含 `chapter_order` 和 `title`，`paragraphs` 每项含 `paragraph_order`、`source_text` 和 `target_text`。
- 任务成功前，预览和下载返回 `409 JOB_NOT_READY`。下载的媒体类型分别为 `application/epub+zip` 和 `application/pdf`。浏览器只访问受保护的下载接口，接口响应不包含内部存储路径。

### 阅读进度同步

仅本人已完成的任务可读写进度。章序与章内段序从 1 开始，语言模式为 `both`、`en` 或 `zh`。前端按段序定位到对应页，页内按段落锚点恢复。首次打开时优先使用服务端进度，尚无记录时可将旧浏览器页码换算为该页首段。服务暂不可用时使用本地记录，提示同步状态。

首次写入使用 `version=0`。后续提交使用上次返回的版本。API 锁定任务，校验账号、成功状态、版本及段落归属后写入。两台设备基于同一版本提交时只接受一次。版本冲突后旧页面停止上传，重新打开时读取新位置。滚动停止 400 毫秒后记录当前段落，快速操作时串行提交并合并尚未发送的变更。

### 管理员监控

API 仅验证独立的 `MONITOR_TOKEN`，普通会话和查询参数不授予监控权限。管理员命令行通过本机接口访问同一份数据。监控查询使用可重复读事务和 MySQL 的 UTC 时钟。

- `workers` 仅列出最近 24 小时上报的进程。每个数据库 Worker 独立上报实际翻译模式、进程状态和上次处理任务的耗时。正常状态为 `idle` 或 `busy`，轮询异常为 `error`，正常退出为 `stopped`。每 10 秒或状态变化时上报，未正常退出且超过 30 秒没有心跳时显示 `offline`。每个进程启动时和运行期间每小时最多清理 1000 条超过 24 小时的旧记录。
- `queue` 按当前保留的任务统计排队、运行、成功、失败和可重试数量，另列运行阶段、过期租约数及最久等待秒数。等待从最近一次进入排队状态的时间算起，空队列返回 `null`。监控不会认领或恢复任务。
- `failures` 按错误码汇总当前失败任务。`upload_bytes` 包含尚未建任务的有效上传和待清理的过期记录，`artifact_bytes` 统计已登记成品。两者均按数据库登记量计算，不含临时文件或未登记文件。

### 任务详情示例

以下示例为翻译已完成、PDF 生成失败时的 `GET /jobs/{job_id}` 响应。任务尚未解析出章段时，`total_paragraphs` 为 `null`，`completed_paragraphs` 为 `0`。无失败信息时 `error` 为 `null`。

```json
{
  "job_id": "5f328a2b-0efa-435a-8357-eb1621a75d4a",
  "display_title": "The Harbor Notebook",
  "source_lang": "en",
  "target_lang": "zh",
  "status": "failed",
  "stage": "exporting",
  "total_paragraphs": 9,
  "completed_paragraphs": 9,
  "error": {
    "code": "EXPORT_FAILED",
    "message": "成品生成失败，可以重试。",
    "retryable": true
  },
  "download_formats": [],
  "created_at": "2026-12-01T06:20:00Z",
  "updated_at": "2026-12-01T06:21:30Z"
}
```

任务详情只有在 `succeeded` 时返回 `download_formats: ["epub", "pdf"]`。部分成品留在服务端供重试复用。

### 错误约定

请求错误使用 `{"error":{"code":"…","message":"…"}}`。后台执行失败通过任务详情中的 `error` 返回，即使任务状态为 `failed`，查询接口本身仍返回 `200`。

| 场景 | HTTP 状态或任务状态 | 错误码与处理 |
| --- | --- | --- |
| 登录失败或会话无效 | `401` | `INVALID_CREDENTIALS` 或 `AUTH_REQUIRED`。提示检查凭据或登录。 |
| 浏览器写请求来源校验失败 | `403` | `ORIGIN_NOT_ALLOWED`。 |
| 任务不存在或不归当前账号 | `404` | `JOB_NOT_FOUND`。 |
| 上传不可用、未使用且已到期，或不归当前账号 | `404` | `UPLOAD_NOT_FOUND`。提示重新选择文件。 |
| 预览章节不存在 | `404` | `CHAPTER_NOT_FOUND`。 |
| 阅读位置无对应章段 | `422` | `READING_POSITION_INVALID`。 |
| 其他设备已保存进度 | `409` | `READING_PROGRESS_CONFLICT`。重新打开并读取最新位置。 |
| 监控未启用或令牌无效 | `404` 或 `401` | `MONITOR_DISABLED` 或 `MONITOR_UNAUTHORIZED`。 |
| 绑定、换绑或解绑验证码发送失败 | `503` | `MAIL_DELIVERY_FAILED`，等待发送间隔后重新申请。 |
| 邮件功能关闭 | `503` | `MAIL_DISABLED`，状态查询仍可用。 |
| 验证码错误、过期、已使用或对应账号不存在 | `400` | `EMAIL_VERIFICATION_FAILED`。 |
| 账号绑定状态不符或目标地址已被绑定 | `409` | `EMAIL_BINDING_CONFLICT`。 |
| 绑定操作发送过于频繁 | `429` | `EMAIL_RATE_LIMITED`，稍后重试。 |
| 用户名已注册 | `409` | `USERNAME_TAKEN`。 |
| 注册用户名或密码不符合规则 | `422` | `INVALID_USERNAME` 或 `INVALID_PASSWORD`。注册页在对应字段旁显示提示。 |
| 任务未成功或无法重试 | `409` | `JOB_NOT_READY` 或 `JOB_NOT_RETRYABLE`。前端可刷新详情。 |
| 文件超过上传限制或格式不支持 | `413` 或 `415` | `FILE_TOO_LARGE` 或 `UNSUPPORTED_FILE_FORMAT`。 |
| TXT 编码无效、正文为空 | `422`，文件预检 | `TXT_INVALID_ENCODING` 或 `EMPTY_BOOK`。提示另存为 UTF-8 或更换文件。 |
| PDF 无可提取文字或需要密码 | `422`，文件预检 | `PDF_NO_TEXT_LAYER` 或 `PDF_PASSWORD_REQUIRED`。提示更换文件。 |
| 文件容器损坏或必要结构缺失 | `422`，文件预检 | `INVALID_SOURCE_FILE`。提示重新导出或更换文件。 |
| 文件预检超过处理预算 | `503`，文件预检 | `FILE_CHECK_TIMEOUT`。提示重试或选择较小的文件。 |
| 请求字段、分页参数或语言方向不受支持 | `422` | `INVALID_REQUEST` 或 `UNSUPPORTED_LANGUAGE_PAIR`。 |
| 成品已登记但存储暂不可读 | `503` | `ARTIFACT_UNAVAILABLE`。记录缺失或读失败，页面提示稍后再试。 |
| 完整解析后发现正文为空或结构无法读取 | `failed`，不可重试 | `EMPTY_BOOK` 或 `INVALID_SOURCE_FILE`。提示更换文件。 |
| 翻译超时、限流或暂时不可用 | `failed`，可重试 | `TRANSLATION_TIMEOUT`、`TRANSLATION_RATE_LIMITED` 或 `TRANSLATION_UNAVAILABLE`。服务端先做有限次尝试，再允许从原任务续跑。 |
| 翻译鉴权失败 | `failed`，修复后可重试 | `TRANSLATION_AUTH_FAILED`。请管理员检查密钥与权限并更新 Worker。 |
| 翻译额度用尽 | `failed`，额度恢复后可重试 | `TRANSLATION_QUOTA_EXCEEDED`。等待可用额度恢复。 |
| 离线词典缺少译文 | `failed`，调整后可重试 | `FIXTURE_TRANSLATION_MISSING`。请管理员补充离线词典或切换翻译模式。 |
| 成品生成失败或 Worker 中断 | `failed`，可重试 | `EXPORT_FAILED` 或 `WORKER_INTERRUPTED`。从已保存的段落和成品恢复。 |

任务详情中的 `error.retryable` 表示允许用户手动续跑原任务。鉴权、额度和离线词典问题会直接结束当前执行，Worker 不会自动重新提交。用户根据提示等待条件恢复后再重试，可复用原任务已经保存的段落。

## 联调与验收

| 用例 | 要观察的设计结果 |
| --- | --- |
| 账号校验与查重 | 单个字母、纯字母及含半角符号的用户名可注册。数字或符号开头、含空白的用户名被拒绝。缺少任一种必需字符的密码被拒绝，特殊符号可选。`Reader01` 与 `reader01` 能分别注册并使用各自的凭据登录。重复提交完全相同的用户名返回 `409`。 |
| 文件选择与错误提示 | 无文字层 PDF、无效 UTF-8 TXT、纯空白 TXT 和损坏的 EPUB 在选文件阶段显示各自原因，个人历史没有新增任务。有图像封面和文字正文的 PDF 可提交。 |
| 快速更换文件与重复确认 | 旧文件的预检结果无法覆盖当前文件。重复提交同一 `upload_id` 只创建一个任务，且创建时只传上传 ID 和语言方向。 |
| 浏览器关闭后重新打开 | 原任务继续处理，重新打开可按原 ID 查询进度。 |
| 双账号和跨设备 | 同账号在另一台设备找到原任务。其他账号请求详情、预览、重试和下载时返回 `404`。 |
| 翻译批次超时 | 已完成段落保留，重试只补缺失译文，前后顺序一致。 |
| 翻译期间删除任务 | 在同一段的第一批送译期间或限流等待期间删除任务，后续批次和自动重试均停止，原任务返回 `404`。已发出的请求仍可能消耗额度。 |
| EPUB 已生成而 PDF 失败 | 失败时下载格式为空。重试复用原任务、译文与 EPUB。补齐 PDF 后开放两个下载入口。 |
| Worker 中断与重复重试 | 旧租约到期后任务可重试，旧执行实例无法登记结果。并发重复请求只会重新排队一次。 |
| 两种成品实测 | EPUB 目录能跳转。PDF 在部署环境中正确渲染中文，长段落跨页后保持原译文顺序。 |
