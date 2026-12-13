package com.yuan.seedboot.model.entity;

import com.baomidou.mybatisplus.annotation.*;
import lombok.Data;

import java.util.Date;

/**
 * 推理结论审核表
 */
@TableName(value = "reasoning_conclusion")
@Data
public class ReasoningConclusion {

    @TableId(type = IdType.AUTO)
    private Long id;

    @TableField("modelId")
    private Long modelId;

    @TableField("ruleId")
    private Long ruleId;

    @TableField("conclusionType")
    private String conclusionType;

    @TableField("content")
    private String content;

    /** 依据事实 JSON（含 head/predicate/tail/confidence/facts） */
    @TableField("factsJson")
    private String factsJson;

    @TableField("status")
    private String status;

    @TableField("reviewerId")
    private Long reviewerId;

    @TableField("reviewTime")
    private Date reviewTime;

    @TableField("createBy")
    private Long createBy;

    @TableField("createTime")
    private Date createTime;

    @TableField("updateTime")
    private Date updateTime;

    @TableLogic
    @TableField("isDeleted")
    private Integer isDeleted;
}
