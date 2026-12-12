-- @contributor Banber84
CREATE TABLE IF NOT EXISTS reading_progress (
    job_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY COMMENT '所属任务，通过任务确定读者',
    chapter_order INT UNSIGNED NOT NULL COMMENT '从 1 开始的章序',
    paragraph_order INT UNSIGNED NOT NULL COMMENT '章内从 1 开始的段序',
    language VARCHAR(4) CHARACTER SET ascii COLLATE ascii_bin NOT NULL COMMENT '阅读模式：both 双语、en 英文、zh 中文',
    version INT UNSIGNED NOT NULL DEFAULT 1 COMMENT '阅读位置版本，更新时递增',
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6) COMMENT '最近保存时间（UTC）',
    FOREIGN KEY (job_id) REFERENCES translation_jobs(id) ON DELETE CASCADE,
    CHECK (chapter_order > 0 AND paragraph_order > 0 AND version > 0),
    CHECK (language IN ('both', 'en', 'zh'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='同一账号在不同设备间共享的阅读位置';
