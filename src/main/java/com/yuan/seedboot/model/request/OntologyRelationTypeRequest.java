package com.yuan.seedboot.model.request;

import lombok.Data;

import java.io.Serializable;

@Data
public class OntologyRelationTypeRequest implements Serializable {

    private Long ontologyId;

    private String relationName;

    private String description;

    private Long sourceEntityTypeId;

    private Long targetEntityTypeId;

    private Integer sortOrder;

    private static final long serialVersionUID = 1L;
}
