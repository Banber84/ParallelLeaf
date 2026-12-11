-- @contributor QiHao
CREATE TABLE IF NOT EXISTS account_profiles (
    user_id BIGINT UNSIGNED PRIMARY KEY COMMENT '首次保存资料时关联的账号编号',
    nickname VARCHAR(64) NOT NULL DEFAULT '' COMMENT '账号显示昵称，空值表示使用用户名',
    bio VARCHAR(300) NOT NULL DEFAULT '' COMMENT '用户填写的个人简介',
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='账号个人资料';
