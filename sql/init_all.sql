-- KGraph 数据库初始化脚本（仅表结构，共 25 张表）
-- 适用版本：MySQL 8.0+ / 字符集 utf8mb4
-- 说明：本脚本包含项目全部表结构（含本体管理、规则推理、工具调用记录）。
SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;

-- ===== 表: user（用户） =====
DROP TABLE IF EXISTS `user`;
CREATE TABLE `user` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `userAccount` varchar(256) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL COMMENT '账号',
  `userPassword` varchar(512) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL COMMENT '密码',
  `userName` varchar(256) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci DEFAULT NULL COMMENT '用户昵称',
  `userAvatar` varchar(1024) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci DEFAULT NULL COMMENT '用户头像',
  `userProfile` varchar(512) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci DEFAULT NULL COMMENT '用户简介',
  `userRole` varchar(256) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'user' COMMENT '用户角色：user/admin',
  `editTime` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '编辑时间',
  `createTime` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updateTime` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `isDelete` tinyint NOT NULL DEFAULT '0' COMMENT '是否删除',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_userAccount` (`userAccount`),
  KEY `idx_userName` (`userName`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='用户表';

-- ===== 表: graph_project（图谱项目） =====
DROP TABLE IF EXISTS `graph_project`;
CREATE TABLE `graph_project` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `projectName` varchar(128) NOT NULL COMMENT '项目名称',
  `projectDescription` text COMMENT '项目描述',
  `storageEngine` varchar(32) DEFAULT 'neo4j' COMMENT '存储引擎类型',
  `isConfiguredStorage` tinyint(1) DEFAULT '0' COMMENT '是否已配置存储引擎: 0-否 1-是',
  `isGraphSpaceCreated` tinyint(1) DEFAULT '0' COMMENT '是否已创建图空间: 0-否 1-是',
  `createBy` bigint DEFAULT NULL COMMENT '创建人ID',
  `createTime` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updateTime` datetime DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `isDeleted` tinyint(1) DEFAULT '0' COMMENT '逻辑删除: 0-未删除 1-已删除',
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='图谱项目表';

-- ===== 表: graph_model（图谱模型） =====
DROP TABLE IF EXISTS `graph_model`;
CREATE TABLE `graph_model` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `projectId` bigint NOT NULL COMMENT '所属项目ID',
  `modelName` varchar(128) NOT NULL COMMENT '模型名称',
  `modelDescription` text COMMENT '模型描述',
  `ontologyId` bigint DEFAULT NULL COMMENT '默认本体ID（为空时使用模型自身的实体/关系类型）',
  `version` int DEFAULT '1' COMMENT '版本号',
  `entityCount` int DEFAULT '0' COMMENT '实体类型数量（缓存统计）',
  `relationCount` int DEFAULT '0' COMMENT '关系类型数量（缓存统计）',
  `createBy` bigint DEFAULT NULL COMMENT '创建人ID',
  `createTime` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updateTime` datetime DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `isDeleted` tinyint(1) DEFAULT '0' COMMENT '逻辑删除: 0-未删除 1-已删除',
  PRIMARY KEY (`id`),
  KEY `idx_projectId` (`projectId`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='图谱模型表';

-- ===== 表: graph_entity_type（模型实体类型） =====
DROP TABLE IF EXISTS `graph_entity_type`;
CREATE TABLE `graph_entity_type` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `modelId` bigint NOT NULL COMMENT '关联模型ID',
  `entityName` varchar(128) NOT NULL COMMENT '实体类型名称',
  `description` varchar(512) DEFAULT NULL COMMENT '实体描述',
  `color` varchar(32) DEFAULT NULL COMMENT '显示颜色',
  `icon` varchar(64) DEFAULT NULL COMMENT '图标',
  `sortOrder` int DEFAULT '0' COMMENT '排序',
  `createTime` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updateTime` datetime DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `isDeleted` tinyint(1) DEFAULT '0' COMMENT '逻辑删除: 0-未删除 1-已删除',
  PRIMARY KEY (`id`),
  KEY `idx_modelId` (`modelId`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='实体类型表';

-- ===== 表: graph_entity_property（实体属性） =====
DROP TABLE IF EXISTS `graph_entity_property`;
CREATE TABLE `graph_entity_property` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `entityTypeId` bigint NOT NULL COMMENT '关联实体类型ID',
  `propertyName` varchar(128) NOT NULL COMMENT '属性名称',
  `propertyType` varchar(32) NOT NULL COMMENT '属性类型: string/number/date/boolean',
  `isRequired` tinyint(1) DEFAULT '0' COMMENT '是否必填: 0-否 1-是',
  `defaultValue` varchar(256) DEFAULT NULL COMMENT '默认值',
  `description` varchar(500) DEFAULT NULL COMMENT '属性描述',
  `sortOrder` int DEFAULT '0' COMMENT '排序',
  `createTime` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `isDeleted` tinyint(1) DEFAULT '0' COMMENT '逻辑删除: 0-未删除 1-已删除',
  PRIMARY KEY (`id`),
  KEY `idx_entityTypeId` (`entityTypeId`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='实体属性表';

-- ===== 表: graph_relation_type（模型关系类型） =====
DROP TABLE IF EXISTS `graph_relation_type`;
CREATE TABLE `graph_relation_type` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `modelId` bigint NOT NULL COMMENT '关联模型ID',
  `relationName` varchar(128) NOT NULL COMMENT '关系名称',
  `description` varchar(512) DEFAULT NULL COMMENT '关系描述',
  `sourceEntityTypeId` bigint NOT NULL COMMENT '起始实体类型ID',
  `targetEntityTypeId` bigint NOT NULL COMMENT '终止实体类型ID',
  `sortOrder` int DEFAULT '0' COMMENT '排序',
  `createTime` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updateTime` datetime DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `isDeleted` tinyint(1) DEFAULT '0' COMMENT '逻辑删除: 0-未删除 1-已删除',
  PRIMARY KEY (`id`),
  KEY `idx_modelId` (`modelId`),
  KEY `idx_sourceEntity` (`sourceEntityTypeId`),
  KEY `idx_targetEntity` (`targetEntityTypeId`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='关系类型表';

-- ===== 表: graph_relation_property（关系属性） =====
DROP TABLE IF EXISTS `graph_relation_property`;
CREATE TABLE `graph_relation_property` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `relationTypeId` bigint NOT NULL COMMENT '关联关系类型ID',
  `propertyName` varchar(128) NOT NULL COMMENT '属性名称',
  `propertyType` varchar(32) NOT NULL COMMENT '属性类型: string/number/date/boolean',
  `isRequired` tinyint(1) DEFAULT '0' COMMENT '是否必填: 0-否 1-是',
  `defaultValue` varchar(256) DEFAULT NULL COMMENT '默认值',
  `description` varchar(500) DEFAULT NULL COMMENT '属性描述',
  `sortOrder` int DEFAULT '0' COMMENT '排序',
  `createTime` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `isDeleted` tinyint(1) DEFAULT '0' COMMENT '逻辑删除: 0-未删除 1-已删除',
  PRIMARY KEY (`id`),
  KEY `idx_relationTypeId` (`relationTypeId`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='关系属性表';

-- ===== 表: graph_ontology（知识图谱本体） =====
DROP TABLE IF EXISTS `graph_ontology`;
CREATE TABLE `graph_ontology` (
  `id` bigint NOT NULL COMMENT '主键ID',
  `name` varchar(128) NOT NULL COMMENT '本体名称',
  `description` text COMMENT '本体描述',
  `domain` varchar(64) DEFAULT NULL COMMENT '领域标签（法律/医疗/金融/通用等）',
  `createBy` bigint DEFAULT NULL COMMENT '创建人ID',
  `createTime` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updateTime` datetime DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `isDeleted` tinyint(1) DEFAULT '0' COMMENT '逻辑删除: 0-未删除 1-已删除',
  PRIMARY KEY (`id`),
  KEY `idx_domain` (`domain`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='知识图谱本体表';

-- ===== 表: graph_ontology_entity_type（本体实体类型） =====
DROP TABLE IF EXISTS `graph_ontology_entity_type`;
CREATE TABLE `graph_ontology_entity_type` (
  `id` bigint NOT NULL COMMENT '主键ID',
  `ontologyId` bigint NOT NULL COMMENT '所属本体ID',
  `entityName` varchar(64) NOT NULL COMMENT '实体类型名称',
  `description` varchar(512) DEFAULT NULL COMMENT '类型描述',
  `color` varchar(16) DEFAULT NULL COMMENT '节点颜色',
  `icon` varchar(64) DEFAULT NULL COMMENT '图标',
  `sortOrder` int DEFAULT '0' COMMENT '排序',
  `createTime` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updateTime` datetime DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `isDeleted` tinyint(1) DEFAULT '0' COMMENT '逻辑删除: 0-未删除 1-已删除',
  PRIMARY KEY (`id`),
  KEY `idx_ontologyId` (`ontologyId`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='本体实体类型表';

-- ===== 表: graph_ontology_relation_type（本体关系类型） =====
DROP TABLE IF EXISTS `graph_ontology_relation_type`;
CREATE TABLE `graph_ontology_relation_type` (
  `id` bigint NOT NULL COMMENT '主键ID',
  `ontologyId` bigint NOT NULL COMMENT '所属本体ID',
  `relationName` varchar(64) NOT NULL COMMENT '关系谓词名称',
  `description` varchar(512) DEFAULT NULL COMMENT '关系描述',
  `sourceEntityTypeId` bigint DEFAULT NULL COMMENT '源实体类型ID（空=任意）',
  `targetEntityTypeId` bigint DEFAULT NULL COMMENT '目标实体类型ID（空=任意）',
  `sortOrder` int DEFAULT '0' COMMENT '排序',
  `createTime` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updateTime` datetime DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `isDeleted` tinyint(1) DEFAULT '0' COMMENT '逻辑删除: 0-未删除 1-已删除',
  PRIMARY KEY (`id`),
  KEY `idx_ontologyId` (`ontologyId`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='本体关系类型表';

-- ===== 表: corpus（语料） =====
DROP TABLE IF EXISTS `corpus`;
CREATE TABLE `corpus` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `projectId` bigint NOT NULL COMMENT '所属项目ID',
  `title` varchar(256) DEFAULT NULL COMMENT '语料标题',
  `content` mediumtext NOT NULL COMMENT '语料文本内容',
  `source` varchar(128) DEFAULT NULL COMMENT '来源: manual(文本输入)/file(文档上传)',
  `filePath` varchar(512) DEFAULT NULL COMMENT '文件路径（预留MinIO）',
  `fileType` varchar(32) DEFAULT NULL COMMENT '文件类型: pdf/docx',
  `mineruTaskId` varchar(128) DEFAULT NULL COMMENT 'MinerU 任务ID',
  `errorMsg` varchar(512) DEFAULT NULL COMMENT '解析失败原因',
  `status` tinyint DEFAULT '0' COMMENT '0-处理中 1-已完成 2-失败',
  `createBy` bigint DEFAULT NULL COMMENT '上传人ID',
  `createTime` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updateTime` datetime DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `isDeleted` tinyint(1) DEFAULT '0' COMMENT '逻辑删除: 0-未删除 1-已删除',
  PRIMARY KEY (`id`),
  KEY `idx_projectId` (`projectId`),
  KEY `idx_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='语料表';

-- ===== 表: corpus_chunk（语料分块） =====
DROP TABLE IF EXISTS `corpus_chunk`;
CREATE TABLE `corpus_chunk` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `corpusId` bigint NOT NULL COMMENT '所属语料ID',
  `projectId` bigint NOT NULL COMMENT '所属项目ID（冗余，便于按项目统计）',
  `chunkIndex` int NOT NULL COMMENT '块序号，从0开始',
  `content` mediumtext NOT NULL COMMENT '块文本',
  `startOffset` int NOT NULL COMMENT '块起始偏移（闭区间，含）',
  `endOffset` int NOT NULL COMMENT '块结束偏移（闭区间，含）',
  `charCount` int NOT NULL COMMENT '块字符数',
  `strategy` varchar(32) NOT NULL COMMENT '分块策略: fixed/sentence/recursive/structure',
  `chunkSize` int DEFAULT NULL COMMENT '生成时的块大小参数（快照）',
  `overlap` int DEFAULT NULL COMMENT '生成时的重叠参数（快照）',
  `customSeparator` varchar(64) DEFAULT NULL COMMENT '生成时的自定义分隔符（快照，仅recursive；避开保留字separator）',
  `createBy` bigint DEFAULT NULL COMMENT '操作人ID',
  `createTime` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `isDeleted` tinyint(1) DEFAULT '0' COMMENT '逻辑删除: 0-未删除 1-已删除',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_corpus_chunk` (`corpusId`,`chunkIndex`),
  KEY `idx_projectId` (`projectId`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='语料分块表';

-- ===== 表: extraction_task（抽取任务） =====
DROP TABLE IF EXISTS `extraction_task`;
CREATE TABLE `extraction_task` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `projectId` bigint NOT NULL COMMENT '项目ID',
  `modelId` bigint NOT NULL COMMENT '图谱模型ID（用哪个本体抽）',
  `corpusId` bigint DEFAULT NULL COMMENT '语料ID（从哪段文本抽），NULL表示手动输入',
  `inputText` mediumtext COMMENT '手动输入文本（corpusId为空时使用）',
  `extractionType` varchar(32) DEFAULT 'LLM' COMMENT '抽取方式: LLM/DL/KOS/STRUCTURE',
  `inputConfig` text COMMENT '抽取配置JSON（模式、Prompt模板ID等）',
  `result` mediumtext COMMENT '抽取结果JSON: {entities:[], relations:[]}',
  `status` tinyint DEFAULT '0' COMMENT '0-排队 1-进行中 2-完成 3-失败',
  `tokenConsumed` int DEFAULT '0' COMMENT 'Token消耗',
  `duration` bigint DEFAULT '0' COMMENT '耗时(毫秒)',
  `createBy` bigint DEFAULT NULL COMMENT '创建人ID',
  `createTime` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updateTime` datetime DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `isDeleted` tinyint(1) DEFAULT '0' COMMENT '逻辑删除: 0-未删除 1-已删除',
  PRIMARY KEY (`id`),
  KEY `idx_projectId` (`projectId`),
  KEY `idx_modelId` (`modelId`),
  KEY `idx_corpusId` (`corpusId`),
  KEY `idx_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='抽取任务表';

-- ===== 表: evaluation_record（评估记录） =====
DROP TABLE IF EXISTS `evaluation_record`;
CREATE TABLE `evaluation_record` (
  `id` bigint NOT NULL COMMENT '雪花ID',
  `taskId` bigint NOT NULL COMMENT '评估的抽取任务ID',
  `sampleSize` int NOT NULL DEFAULT '30' COMMENT '抽样数（0=全部）',
  `overall` decimal(6,4) DEFAULT NULL COMMENT '综合得分0-1',
  `result` longtext COMMENT '完整评估报告JSON',
  `tokenConsumed` int DEFAULT NULL COMMENT 'Token消耗',
  `duration` bigint DEFAULT NULL COMMENT '耗时ms',
  `isDeleted` tinyint NOT NULL DEFAULT '0' COMMENT '逻辑删除',
  `createBy` bigint DEFAULT NULL COMMENT '创建人ID',
  `createTime` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  KEY `idx_task` (`taskId`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='评估记录表';

-- ===== 表: annotation_task（标注任务） =====
DROP TABLE IF EXISTS `annotation_task`;
CREATE TABLE `annotation_task` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `taskName` varchar(128) NOT NULL COMMENT '标注任务名称',
  `projectId` bigint NOT NULL COMMENT '所属项目ID',
  `corpusId` bigint DEFAULT NULL COMMENT '语料ID',
  `corpusTitle` varchar(256) DEFAULT NULL COMMENT '语料标题',
  `text` mediumtext COMMENT '标注原文',
  `annotator` varchar(64) DEFAULT NULL COMMENT '标注员',
  `reviewer` varchar(64) DEFAULT NULL COMMENT '审核员',
  `totalSentences` int DEFAULT '0' COMMENT '总句子数',
  `annotatedSentences` int DEFAULT '0' COMMENT '已标注句子数',
  `entities` mediumtext COMMENT '实体标注JSON: [{text,type,sentenceIdx,start,end}]',
  `relations` mediumtext COMMENT '关系标注JSON: [{head,headId,relation,tail,tailId}]',
  `createBy` bigint DEFAULT NULL COMMENT '创建人ID',
  `createTime` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updateTime` datetime DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `isDeleted` tinyint(1) DEFAULT '0' COMMENT '逻辑删除: 0-未删除 1-已删除',
  PRIMARY KEY (`id`),
  KEY `idx_projectId` (`projectId`),
  KEY `idx_corpusId` (`corpusId`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='标注任务表';

-- ===== 表: train_task（训练任务） =====
DROP TABLE IF EXISTS `train_task`;
CREATE TABLE `train_task` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `taskName` varchar(128) NOT NULL COMMENT '训练任务名称',
  `projectId` bigint NOT NULL COMMENT '所属项目ID',
  `annotationTaskId` bigint DEFAULT NULL COMMENT '关联标注任务ID',
  `dataset` varchar(256) DEFAULT NULL COMMENT '训练数据集名称',
  `architecture` varchar(64) NOT NULL COMMENT '模型架构: BiLSTM-CRF/BERT-CRF/SPAN-BERT/BERT-RE',
  `version` varchar(32) DEFAULT NULL COMMENT '版本号',
  `status` varchar(32) DEFAULT 'pending' COMMENT '训练状态: pending/training/done/failed',
  `progress` int DEFAULT '0' COMMENT '训练进度百分比',
  `currentEpoch` int DEFAULT '0' COMMENT '当前轮次',
  `epochs` int DEFAULT '20' COMMENT '总轮次',
  `config` text COMMENT '训练配置JSON',
  `metrics` text COMMENT '训练指标JSON: {loss,precision,recall,f1}',
  `history` mediumtext COMMENT '训练历史JSON: [{epoch,loss,precision,recall,f1}]',
  `createBy` bigint DEFAULT NULL COMMENT '创建人ID',
  `createTime` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updateTime` datetime DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `isDeleted` tinyint(1) DEFAULT '0' COMMENT '逻辑删除: 0-未删除 1-已删除',
  PRIMARY KEY (`id`),
  KEY `idx_projectId` (`projectId`),
  KEY `idx_annotationTaskId` (`annotationTaskId`),
  KEY `idx_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='训练任务表';

-- ===== 表: rule（推理规则主表） =====
DROP TABLE IF EXISTS `rule`;
CREATE TABLE `rule` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `modelId` bigint NOT NULL COMMENT '所属图谱模型ID',
  `name` varchar(100) NOT NULL COMMENT '规则名称',
  `description` varchar(500) DEFAULT NULL COMMENT '规则描述',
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

-- ===== 表: rule_condition（规则条件） =====
DROP TABLE IF EXISTS `rule_condition`;
CREATE TABLE `rule_condition` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `ruleId` bigint NOT NULL COMMENT '规则ID',
  `kind` varchar(32) NOT NULL COMMENT '条件类型 entity_type/property/relation/temporal',
  `varName` varchar(20) NOT NULL DEFAULT '' COMMENT '变量名 ?t/?asset',
  `params` json DEFAULT NULL COMMENT '条件参数JSON',
  `sortOrder` int NOT NULL DEFAULT '0' COMMENT '排序',
  `createTime` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updateTime` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `isDeleted` tinyint NOT NULL DEFAULT '0' COMMENT '逻辑删除 0-正常 1-删除',
  PRIMARY KEY (`id`),
  KEY `idx_ruleId` (`ruleId`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='规则条件表';

-- ===== 表: rule_action（规则动作） =====
DROP TABLE IF EXISTS `rule_action`;
CREATE TABLE `rule_action` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `ruleId` bigint NOT NULL COMMENT '规则ID',
  `kind` varchar(32) NOT NULL COMMENT '动作类型 recommend/derive_relation',
  `content` text COMMENT '建议文案（含 ?t 等占位符）',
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

-- ===== 表: reasoning_conclusion（推理结论审核） =====
DROP TABLE IF EXISTS `reasoning_conclusion`;
CREATE TABLE `reasoning_conclusion` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `modelId` bigint NOT NULL COMMENT '图谱模型ID',
  `ruleId` bigint DEFAULT NULL COMMENT '来源规则ID',
  `conclusionType` varchar(32) NOT NULL COMMENT '结论类型 recommend/derived_relation',
  `content` text COMMENT '结论内容',
  `factsJson` json DEFAULT NULL COMMENT '依据事实JSON',
  `status` varchar(16) NOT NULL DEFAULT 'pending' COMMENT '状态 pending/approved/rejected',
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

-- ===== 表: chat_session（智能问答会话） =====
DROP TABLE IF EXISTS `chat_session`;
CREATE TABLE `chat_session` (
  `sessionId` varchar(64) NOT NULL COMMENT '会话ID',
  `userId` bigint NOT NULL COMMENT '用户ID（隔离用）',
  `title` varchar(64) NOT NULL DEFAULT '' COMMENT 'AI 生成或用户指定的会话标题',
  `createdAt` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updatedAt` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`sessionId`),
  KEY `idx_userId` (`userId`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='会话表';

-- ===== 表: chat_history（对话消息） =====
DROP TABLE IF EXISTS `chat_history`;
CREATE TABLE `chat_history` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `message` mediumtext NOT NULL COMMENT '消息内容',
  `messageType` varchar(32) NOT NULL COMMENT '消息角色: user/ai',
  `sessionId` varchar(255) NOT NULL COMMENT '会话ID',
  `userId` bigint NOT NULL COMMENT '创建用户ID',
  `createTime` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updateTime` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `isDelete` tinyint NOT NULL DEFAULT '0' COMMENT '是否删除',
  PRIMARY KEY (`id`),
  KEY `idx_sessionId` (`sessionId`),
  KEY `idx_createTime` (`createTime`),
  KEY `idx_appId_createTime` (`sessionId`,`createTime`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='对话历史表';

-- ===== 表: chat_tool_call（智能问答工具调用记录） =====
DROP TABLE IF EXISTS `chat_tool_call`;
CREATE TABLE `chat_tool_call` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `sessionId` varchar(64) NOT NULL COMMENT '会话ID',
  `turnId` bigint DEFAULT NULL COMMENT '所属轮次（= chat_history 中该轮 user 消息的 id）',
  `toolName` varchar(128) NOT NULL COMMENT '工具名',
  `args` json DEFAULT NULL COMMENT '入参',
  `result` mediumtext COMMENT '出参/返回文本',
  `status` varchar(16) NOT NULL DEFAULT 'running' COMMENT 'running/done/error',
  `errorMessage` varchar(512) DEFAULT NULL COMMENT '失败信息',
  `durationMs` int DEFAULT NULL COMMENT '耗时毫秒',
  `userId` bigint NOT NULL COMMENT '用户ID',
  `createTime` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `isDelete` tinyint NOT NULL DEFAULT '0' COMMENT '是否删除',
  PRIMARY KEY (`id`),
  KEY `idx_session_turn` (`sessionId`,`turnId`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='智能问答工具调用记录';

-- ===== 表: llm_model（LLM 模型配置） =====
DROP TABLE IF EXISTS `llm_model`;
CREATE TABLE `llm_model` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `provider` varchar(32) NOT NULL COMMENT '供应商: deepseek/qwen/glm',
  `model_name` varchar(64) NOT NULL COMMENT 'API调用名',
  `display_name` varchar(64) NOT NULL COMMENT '前端展示名',
  `base_url` varchar(128) NOT NULL COMMENT '供应商API地址',
  `api_key` varchar(128) NOT NULL COMMENT 'API Key',
  `is_reasoner` tinyint DEFAULT '0' COMMENT '推理模型标记(思维链)',
  `temperature` decimal(3,2) DEFAULT '0.30' COMMENT '温度',
  `enabled` tinyint DEFAULT '1' COMMENT '是否启用',
  `sort_order` int DEFAULT '0' COMMENT '排序',
  `userId` bigint DEFAULT NULL COMMENT '所属用户ID（预留，模型管理用）',
  `isDeleted` bigint DEFAULT '0' COMMENT '逻辑删除',
  `create_time` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_time` datetime DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `context_window` int DEFAULT NULL COMMENT '上下文窗口(tokens)，NULL则按供应商默认',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_model` (`provider`,`model_name`,`isDeleted`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='LLM模型表';

-- ===== 表: request_log（模型调用日志） =====
DROP TABLE IF EXISTS `request_log`;
CREATE TABLE `request_log` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `userId` bigint DEFAULT NULL COMMENT '用户ID',
  `apiKeyId` bigint DEFAULT NULL COMMENT 'API Key ID',
  `modelName` varchar(128) NOT NULL COMMENT '使用的模型名称',
  `promptTokens` int NOT NULL DEFAULT '0' COMMENT '输入Token数',
  `completionTokens` int NOT NULL DEFAULT '0' COMMENT '输出Token数',
  `totalTokens` int NOT NULL DEFAULT '0' COMMENT '总Token数',
  `duration` int NOT NULL DEFAULT '0' COMMENT '请求耗时（毫秒）',
  `status` varchar(32) NOT NULL DEFAULT 'success' COMMENT '状态：success/failed',
  `errorMessage` text COMMENT '错误信息',
  `createTime` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updateTime` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  KEY `idx_userId` (`userId`),
  KEY `idx_apiKeyId` (`apiKeyId`),
  KEY `idx_createTime` (`createTime`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='请求日志表';

SET FOREIGN_KEY_CHECKS = 1;
