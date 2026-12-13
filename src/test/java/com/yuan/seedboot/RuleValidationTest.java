package com.yuan.seedboot;

import com.yuan.seedboot.exception.BusinessException;
import com.yuan.seedboot.model.request.RuleConditionRequest;
import com.yuan.seedboot.service.Impl.RuleServiceImpl;
import org.junit.jupiter.api.Test;

import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;

import static org.junit.jupiter.api.Assertions.*;

/** 临时回归测试：验证规则动作变量引用校验。验证后删除，不进入仓库。 */
class RuleValidationTest {

    private final RuleServiceImpl svc = new RuleServiceImpl();

    @SuppressWarnings("unchecked")
    private Set<String> collect(List<RuleConditionRequest> conds) throws Exception {
        Method m = RuleServiceImpl.class.getDeclaredMethod("collectVariables", List.class);
        m.setAccessible(true);
        return (Set<String>) m.invoke(svc, conds);
    }

    private void validate(String text, Set<String> vars) throws Exception {
        Method m = RuleServiceImpl.class.getDeclaredMethod(
                "validatePlaceholders", String.class, Set.class, String.class);
        m.setAccessible(true);
        try {
            m.invoke(svc, text, vars, "test");
        } catch (java.lang.reflect.InvocationTargetException e) {
            Throwable cause = e.getCause();
            if (cause instanceof Exception) {
                throw (Exception) cause;
            }
            throw e;
        }
    }

    private static RuleConditionRequest cond(String kind, String varName, String params) {
        RuleConditionRequest c = new RuleConditionRequest();
        c.setKind(kind);
        c.setVarName(varName);
        c.setParams(params);
        return c;
    }

    @Test
    void collectVariables从条件与relation两端收集() throws Exception {
        List<RuleConditionRequest> conds = new ArrayList<>();
        conds.add(cond("entity_type", "?t", "{\"type\":\"作战平台\"}"));
        conds.add(cond("property", "?t", "{\"attr\":\"side\",\"op\":\"!=\",\"value\":\"中国\"}"));
        conds.add(cond("relation", "", "{\"head\":\"?t\",\"tail\":\"?asset\",\"predicate\":\"威胁\"}"));
        conds.add(cond("property", "?asset", "{\"attr\":\"side\",\"op\":\"=\",\"value\":\"中国\"}"));

        Set<String> vars = collect(conds);
        assertEquals(Set.of("?t", "?asset"), vars);
    }

    @Test
    void 引用已声明变量不抛错() throws Exception {
        validate("对「?t」执行前出拦截/反制，保护我方资产「?asset」", Set.of("?t", "?asset"));
    }

    @Test
    void 引用未声明变量抛业务异常() throws Exception {
        assertThrows(BusinessException.class,
                () -> validate("?action", Set.of("?t", "?asset")));
        assertThrows(BusinessException.class,
                () -> validate("对「?t」执行，保护「?undefined」", Set.of("?t")));
    }
}
