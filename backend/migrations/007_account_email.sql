-- @contributor Banber84
CREATE TABLE IF NOT EXISTS user_emails (
    user_id BIGINT UNSIGNED PRIMARY KEY COMMENT '每个账号最多绑定一个已验证邮箱',
    email VARCHAR(254) CHARACTER SET ascii COLLATE ascii_bin NOT NULL COMMENT '验证通过的收件地址，保留本地部分大小写',
    normalized_email VARCHAR(254) CHARACTER SET ascii COLLATE ascii_bin
        GENERATED ALWAYS AS (LOWER(email)) STORED NOT NULL UNIQUE COMMENT '用于唯一匹配的全小写地址',
    verified_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) COMMENT '最近一次完成绑定或换绑的 UTC 时间',
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='已验证的账号邮箱';

CREATE TABLE IF NOT EXISTS email_verifications (
    user_id BIGINT UNSIGNED NOT NULL COMMENT '本次验证关联的账号',
    purpose VARCHAR(24) CHARACTER SET ascii COLLATE ascii_bin NOT NULL COMMENT '绑定、换绑、解绑或重置密码的用途',
    email VARCHAR(254) CHARACTER SET ascii COLLATE ascii_bin NOT NULL COMMENT '实际收件地址',
    code_hash BINARY(32) NOT NULL COMMENT '绑定账号、用途和收件地址的验证码 HMAC-SHA256',
    attempts TINYINT UNSIGNED NOT NULL DEFAULT 0 COMMENT '本次验证已失败的次数',
    expires_at DATETIME(6) NOT NULL COMMENT '失效时间（UTC）',
    PRIMARY KEY (user_id, purpose),
    INDEX (expires_at),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='各账号每种用途仅保留最新一次验证，成功时删除';

CREATE TABLE IF NOT EXISTS email_send_limits (
    scope_hash BINARY(32) PRIMARY KEY COMMENT '带范围前缀的来源地址或邮箱 HMAC-SHA256',
    sent_at JSON NOT NULL COMMENT '滑动窗口内计入限额的请求时间戳数组（秒）',
    expires_at DATETIME(6) NOT NULL COMMENT '限流记录可清理时间（UTC）',
    INDEX (expires_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='跨进程共享的邮件发送频率限制';
