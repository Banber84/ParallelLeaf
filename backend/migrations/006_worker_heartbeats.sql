-- @contributor Banber84
CREATE TABLE IF NOT EXISTS worker_heartbeats (
    worker_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY COMMENT '每次启动重新生成的进程 UUID',
    translation_mode VARCHAR(16) NOT NULL COMMENT '进程实际使用的翻译模式',
    state VARCHAR(12) NOT NULL COMMENT '进程上报状态：idle、busy、error 或 stopped',
    started_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) COMMENT '首次上报时间（UTC）',
    last_seen_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) COMMENT '上次心跳时间（UTC）',
    last_run_ms BIGINT UNSIGNED NULL COMMENT '上次处理一条任务的耗时（毫秒），尚未处理时为空',
    INDEX (last_seen_at),
    CHECK (state IN ('idle', 'busy', 'error', 'stopped'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='数据库 Worker 进程状态，不保存任务和账号信息';
