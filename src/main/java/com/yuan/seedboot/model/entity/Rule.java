package com.yuan.seedboot.model.entity;

import com.baomidou.mybatisplus.annotation.*;
import lombok.Data;

import java.util.Date;

/**
 * 规则主表
 */
@TableName(value = "rule")
@Data
public class Rule {

    @TableId(type = IdType.AUTO)
    private Long id;

    @TableField("modelId")
    private Long modelId;

    @TableField("name")
    private String name;

    @TableField("description")
    private String description;

    @TableField("priority")
    private Integer priority;

    @TableField("enabled")
    private Integer enabled;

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
