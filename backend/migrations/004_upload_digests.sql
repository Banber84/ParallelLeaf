-- @contributor Banber84
CREATE TABLE IF NOT EXISTS upload_digests (
    upload_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY COMMENT '通过预检的上传编号',
    sha256 BINARY(32) NOT NULL COMMENT '上传原始字节的 SHA-256',
    FOREIGN KEY (upload_id) REFERENCES job_uploads(id) ON DELETE CASCADE,
    INDEX (sha256)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='上传文件内容摘要';
