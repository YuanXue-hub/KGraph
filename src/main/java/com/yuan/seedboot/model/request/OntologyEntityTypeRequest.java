package com.yuan.seedboot.model.request;

import lombok.Data;

import java.io.Serializable;

@Data
public class OntologyEntityTypeRequest implements Serializable {

    private Long ontologyId;

    private String entityName;

    private String description;

    private String color;

    private String icon;

    private Integer sortOrder;

    private static final long serialVersionUID = 1L;
}
