package com.yuan.seedboot.model.entity;

import com.baomidou.mybatisplus.annotation.*;
import lombok.Data;

import java.util.Date;

/**
 * 规则条件表（一条规则多个条件，AND 组合）
 */
@TableName(value = "rule_condition")
@Data
public class RuleCondition {

    @TableId(type = IdType.AUTO)
    private Long id;

    @TableField("ruleId")
    private Long ruleId;

    @TableField("kind")
    private String kind;

    @TableField("varName")
    private String varName;

    /** 条件参数 JSON 字符串 */
    @TableField("params")
    private String params;

    @TableField("sortOrder")
    private Integer sortOrder;

    @TableField("createTime")
    private Date createTime;

    @TableField("updateTime")
    private Date updateTime;

    @TableLogic
    @TableField("isDeleted")
    private Integer isDeleted;
}
