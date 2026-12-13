-- =====================================================================
-- 规则推理引擎 数据表（P1 规则入库）
-- 命名规则与项目现有实体一致：表名 snake_case，字段 camelCase，
-- 通用字段含 createTime / updateTime / isDeleted（逻辑删除，0=正常 1=删除），
-- 主表额外含 createBy。
-- =====================================================================

-- 规则主表
DROP TABLE IF EXISTS `rule`;
CREATE TABLE `rule` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `modelId` bigint NOT NULL COMMENT '所属图谱模型ID',
  `name` varchar(100) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL COMMENT '规则名称',
  `description` varchar(500) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci DEFAULT NULL COMMENT '规则描述',
  `priority` int NOT NULL DEFAULT '0' COMMENT '优先级，越大越先匹配',
  `enabled` tinyint NOT NULL DEFAULT '1' COMMENT '是否启用 0-否 1-是',
  `createBy` bigint DEFAULT NULL COMMENT '创建人ID',
  `createTime` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updateTime` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `isDeleted` tinyint NOT NULL DEFAULT '0' COMMENT '逻辑删除 0-正常 1-删除',
  PRIMARY KEY (`id`),
  KEY `idx_modelId` (`modelId`),
  KEY `idx_enabled` (`enabled`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='规则主表';

-- 规则条件表（一条规则多个条件，AND 组合）
DROP TABLE IF EXISTS `rule_condition`;
CREATE TABLE `rule_condition` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `ruleId` bigint NOT NULL COMMENT '规则ID',
  `kind` varchar(32) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL COMMENT '条件类型 entity_type/property/relation/temporal',
  `varName` varchar(20) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT '' COMMENT '变量名 ?t/?asset',
  `params` json DEFAULT NULL COMMENT '条件参数JSON',
  `sortOrder` int NOT NULL DEFAULT '0' COMMENT '排序',
  `createTime` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updateTime` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `isDeleted` tinyint NOT NULL DEFAULT '0' COMMENT '逻辑删除 0-正常 1-删除',
  PRIMARY KEY (`id`),
  KEY `idx_ruleId` (`ruleId`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='规则条件表';

-- 规则动作表（一条规则多个动作）
DROP TABLE IF EXISTS `rule_action`;
CREATE TABLE `rule_action` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `ruleId` bigint NOT NULL COMMENT '规则ID',
  `kind` varchar(32) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL COMMENT '动作类型 recommend/derive_relation',
  `content` text CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci COMMENT '建议文案（含 ?t 占位符）',
  `confidence` decimal(3,2) DEFAULT '1.00' COMMENT '置信度',
  `head` varchar(100) DEFAULT '' COMMENT 'derive_relation: 关系头实体占位符',
  `predicate` varchar(100) DEFAULT '' COMMENT 'derive_relation: 关系谓词',
  `tail` varchar(100) DEFAULT '' COMMENT 'derive_relation: 关系尾实体占位符',
  `createTime` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updateTime` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `isDeleted` tinyint NOT NULL DEFAULT '0' COMMENT '逻辑删除 0-正常 1-删除',
  PRIMARY KEY (`id`),
  KEY `idx_ruleId` (`ruleId`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='规则动作表';

-- 推理结论审核表（支撑人工审核，P2 使用）
DROP TABLE IF EXISTS `reasoning_conclusion`;
CREATE TABLE `reasoning_conclusion` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `modelId` bigint NOT NULL COMMENT '图谱模型ID',
  `ruleId` bigint DEFAULT NULL COMMENT '来源规则ID',
  `conclusionType` varchar(32) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL COMMENT '结论类型 recommend/derived_relation',
  `content` text CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci COMMENT '结论内容',
  `factsJson` json DEFAULT NULL COMMENT '依据事实JSON',
  `status` varchar(16) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'pending' COMMENT '状态 pending/approved/rejected',
  `reviewerId` bigint DEFAULT NULL COMMENT '审核人ID',
  `reviewTime` datetime DEFAULT NULL COMMENT '审核时间',
  `createBy` bigint DEFAULT NULL COMMENT '创建人ID',
  `createTime` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updateTime` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `isDeleted` tinyint NOT NULL DEFAULT '0' COMMENT '逻辑删除 0-正常 1-删除',
  PRIMARY KEY (`id`),
  KEY `idx_modelId` (`modelId`),
  KEY `idx_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='推理结论审核表';

-- =====================================================================
-- 预置数据：西太平洋军事态势 3 条 P0 战法规则
-- 注意：modelId=2131716886746906626 为演示用「西太平洋态势图谱模型」，
--       部署到其他环境时请按实际图谱模型 ID 替换下方所有 modelId。
-- =====================================================================

-- 规则 1：外部威胁目标拦截（priority=10）
INSERT INTO `rule` (`id`, `modelId`, `name`, `description`, `priority`, `enabled`, `createBy`) VALUES
  (1, 2131716886746906626, '外部威胁目标拦截', '敌方作战平台威胁我方作战平台时，执行前出拦截反制', 10, 1, 1);
INSERT INTO `rule_condition` (`ruleId`, `kind`, `varName`, `params`, `sortOrder`) VALUES
  (1, 'entity_type', '?t', '{"type":"作战平台"}', 1),
  (1, 'property', '?t', '{"attr":"side","op":"!=","value":"中国"}', 2),
  (1, 'relation', '', '{"head":"?t","predicate":"威胁","tail":"?asset","direction":"out"}', 3),
  (1, 'property', '?asset', '{"attr":"side","op":"=","value":"中国"}', 4);
INSERT INTO `rule_action` (`ruleId`, `kind`, `content`, `confidence`) VALUES
  (1, 'recommend', '对「?t」执行前出拦截/反制，保护我方资产「?asset」', 1.00);

-- 规则 2：反航母打击（priority=9）
INSERT INTO `rule` (`id`, `modelId`, `name`, `description`, `priority`, `enabled`, `createBy`) VALUES
  (2, 2131716886746906626, '反航母打击', '我方反舰武器可打击敌方航母时，实施反舰打击', 9, 1, 1);
INSERT INTO `rule_condition` (`ruleId`, `kind`, `varName`, `params`, `sortOrder`) VALUES
  (2, 'entity_type', '?w', '{"type":"武器"}', 1),
  (2, 'property', '?w', '{"attr":"weaponType","op":"contains","value":"反舰"}', 2),
  (2, 'relation', '', '{"head":"?w","predicate":"打击","tail":"?ship","direction":"out"}', 3),
  (2, 'entity_type', '?ship', '{"type":"作战平台"}', 4),
  (2, 'property', '?ship', '{"attr":"platformType","op":"=","value":"航空母舰"}', 5);
INSERT INTO `rule_action` (`ruleId`, `kind`, `content`, `confidence`) VALUES
  (2, 'recommend', '使用「?w」对「?ship」实施反舰打击', 1.00);

-- 规则 3：隐身战机部署预警（priority=8）
INSERT INTO `rule` (`id`, `modelId`, `name`, `description`, `priority`, `enabled`, `createBy`) VALUES
  (3, 2131716886746906626, '隐身战机部署预警', '敌方隐身战斗机部署于某基地时，进行持续跟踪监视', 8, 1, 1);
INSERT INTO `rule_condition` (`ruleId`, `kind`, `varName`, `params`, `sortOrder`) VALUES
  (3, 'entity_type', '?f', '{"type":"作战平台"}', 1),
  (3, 'property', '?f', '{"attr":"platformType","op":"contains","value":"隐身"}', 2),
  (3, 'property', '?f', '{"attr":"side","op":"=","value":"美国"}', 3),
  (3, 'relation', '', '{"head":"?f","predicate":"部署于","tail":"?base","direction":"out"}', 4),
  (3, 'entity_type', '?base', '{"type":"军事基地"}', 5);
INSERT INTO `rule_action` (`ruleId`, `kind`, `content`, `confidence`) VALUES
  (3, 'recommend', '对部署于「?base」的「?f」进行持续跟踪监视', 1.00);
