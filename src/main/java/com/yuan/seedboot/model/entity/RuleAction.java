package com.yuan.seedboot.model.entity;

import com.baomidou.mybatisplus.annotation.*;
import lombok.Data;

import java.util.Date;

/**
 * 规则动作表（一条规则多个动作）
 */
@TableName(value = "rule_action")
@Data
public class RuleAction {

    @TableId(type = IdType.AUTO)
    private Long id;

    @TableField("ruleId")
    private Long ruleId;

    @TableField("kind")
    private String kind;

    @TableField("content")
    private String content;

    @TableField("confidence")
    private Double confidence;

    @TableField("head")
    private String head;

    @TableField("predicate")
    private String predicate;

    @TableField("tail")
    private String tail;

    @TableField("createTime")
    private Date createTime;

    @TableField("updateTime")
    private Date updateTime;

    @TableLogic
    @TableField("isDeleted")
    private Integer isDeleted;
}
