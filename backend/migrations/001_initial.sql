-- @contributor QiHao
-- 初始迁移可在建表中断后重跑。迁移入口登记版本及摘要。
CREATE TABLE IF NOT EXISTS users (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY COMMENT '账号编号',
    username VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL UNIQUE COMMENT '保留大小写的用户名',
    password_hash VARCHAR(255) NOT NULL COMMENT 'Argon2id 密码哈希',
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) COMMENT '注册时间（UTC）'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='用户账号';

CREATE TABLE IF NOT EXISTS user_sessions (
    token_hash BINARY(32) PRIMARY KEY COMMENT '会话令牌的 SHA-256 摘要',
    user_id BIGINT UNSIGNED NOT NULL COMMENT '登录账号',
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) COMMENT '登录时间（UTC）',
    expires_at DATETIME(6) NOT NULL COMMENT '会话到期时间（UTC）',
    revoked_at DATETIME(6) NULL COMMENT '退出时间（UTC）',
    FOREIGN KEY (user_id) REFERENCES users(id),
    INDEX (expires_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='各设备的登录会话';

CREATE TABLE IF NOT EXISTS job_uploads (
    id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY COMMENT '上传 UUID',
    user_id BIGINT UNSIGNED NOT NULL COMMENT '上传者',
    original_filename VARCHAR(255) NOT NULL COMMENT '原始文件名',
    source_storage_key VARCHAR(255) COLLATE utf8mb4_bin NOT NULL UNIQUE COMMENT '原书相对存储键',
    input_format VARCHAR(4) CHARACTER SET ascii COLLATE ascii_bin NOT NULL COMMENT '原书格式',
    size_bytes BIGINT UNSIGNED NOT NULL COMMENT '原书字节数',
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) COMMENT '预检通过时间（UTC）',
    expires_at DATETIME(6) NOT NULL COMMENT '首次创建任务的截止时间（UTC）',
    UNIQUE (id, user_id),
    FOREIGN KEY (user_id) REFERENCES users(id),
    INDEX (expires_at),
    CHECK (input_format IN ('txt', 'epub', 'pdf'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='已通过预检的原书';

CREATE TABLE IF NOT EXISTS translation_jobs (
    id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY COMMENT '任务 UUID',
    user_id BIGINT UNSIGNED NOT NULL COMMENT '任务所属账号',
    upload_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL UNIQUE COMMENT '已预检上传',
    book_title VARCHAR(255) NULL COMMENT '解析取得的书名，缺省使用原始文件名',
    source_lang VARCHAR(16) NOT NULL COMMENT '源语言',
    target_lang VARCHAR(16) NOT NULL COMMENT '目标语言',
    status VARCHAR(10) CHARACTER SET ascii COLLATE ascii_bin NOT NULL DEFAULT 'pending' COMMENT '任务状态',
    stage VARCHAR(12) CHARACTER SET ascii COLLATE ascii_bin NULL COMMENT '当前或上次执行阶段',
    failure_code VARCHAR(40) NULL COMMENT '最近一次失败码',
    failure_retryable BOOLEAN NOT NULL DEFAULT FALSE COMMENT '是否允许原任务续跑',
    claim_token BINARY(16) NULL COMMENT '本次执行的随机令牌',
    lease_expires_at DATETIME(6) NULL COMMENT '当前租约截止时间（UTC）',
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) COMMENT '创建时间（UTC）',
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6) COMMENT '最近更新时间（UTC）',
    FOREIGN KEY (user_id) REFERENCES users(id),
    FOREIGN KEY (upload_id, user_id) REFERENCES job_uploads(id, user_id),
    INDEX (user_id, created_at, id),
    INDEX (status, created_at, id),
    INDEX (status, lease_expires_at),
    CHECK (status IN ('pending', 'running', 'succeeded', 'failed')),
    CHECK (stage IN ('parsing', 'translating', 'exporting')),
    CHECK ((status = 'running' AND stage IS NOT NULL AND claim_token IS NOT NULL AND lease_expires_at IS NOT NULL)
        OR (status <> 'running' AND claim_token IS NULL AND lease_expires_at IS NULL)),
    CHECK ((status = 'failed' AND failure_code IS NOT NULL)
        OR (status <> 'failed' AND failure_code IS NULL AND failure_retryable = FALSE))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='个人翻译任务及执行租约';

CREATE TABLE IF NOT EXISTS job_chapters (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY COMMENT '章节编号',
    job_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL COMMENT '所属任务',
    chapter_order INT UNSIGNED NOT NULL COMMENT '从 1 开始的章序',
    title VARCHAR(255) NOT NULL COMMENT '章标题',
    UNIQUE (job_id, chapter_order),
    FOREIGN KEY (job_id) REFERENCES translation_jobs(id),
    CHECK (chapter_order > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='按阅读顺序保存的章节';

CREATE TABLE IF NOT EXISTS job_paragraphs (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY COMMENT '段落编号',
    chapter_id BIGINT UNSIGNED NOT NULL COMMENT '所属章节',
    paragraph_order INT UNSIGNED NOT NULL COMMENT '章内从 1 开始的段序',
    source_text LONGTEXT NOT NULL COMMENT '英文正文',
    target_text LONGTEXT NULL COMMENT '完整中文译文，空值表示尚未完成',
    UNIQUE (chapter_id, paragraph_order),
    FOREIGN KEY (chapter_id) REFERENCES job_chapters(id),
    CHECK (paragraph_order > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='双语对照段落';

CREATE TABLE IF NOT EXISTS job_artifacts (
    job_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL COMMENT '所属任务',
    format VARCHAR(4) CHARACTER SET ascii COLLATE ascii_bin NOT NULL COMMENT '成品格式',
    storage_key VARCHAR(255) COLLATE utf8mb4_bin NOT NULL UNIQUE COMMENT '已校验文件的相对存储键',
    size_bytes BIGINT UNSIGNED NOT NULL COMMENT '成品字节数',
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) COMMENT '本文件登记时间（UTC）',
    PRIMARY KEY (job_id, format),
    FOREIGN KEY (job_id) REFERENCES translation_jobs(id),
    CHECK (format IN ('epub', 'pdf'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='已校验的双语成品';
