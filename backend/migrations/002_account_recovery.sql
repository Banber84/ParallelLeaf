-- @contributor QiHao
CREATE TABLE IF NOT EXISTS account_recovery (
    user_id BIGINT UNSIGNED PRIMARY KEY COMMENT '注册时关联的账号编号',
    answers_hash VARCHAR(255) NOT NULL COMMENT '三道固定问题按顺序编码后的 Argon2id 加盐摘要',
    failures TINYINT UNSIGNED NOT NULL DEFAULT 0 COMMENT '连续错误次数，成功或冷却结束后清零',
    blocked_until DATETIME(6) NULL DEFAULT NULL COMMENT '第五次错误后允许再次验证的 UTC 时间',
    FOREIGN KEY (user_id) REFERENCES users(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='按用户名找回密码的验证资料';
