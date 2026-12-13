package com.yuan.seedboot.config;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Primary;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;

import javax.sql.DataSource;

/**
 * 事务管理器配置。
 *
 * 项目同时引入 Spring Data Neo4j 与 MyBatis，Spring Boot 自动配置下
 * Neo4jTransactionManager 会成为 primary PlatformTransactionManager，
 * 导致 @Transactional 默认走 Neo4j 事务；MyBatis 的 MySQL 写操作不进入
 * 该事务，异常时无法回滚（脏数据残留）。
 *
 * 此处显式注册 @Primary 的 DataSourceTransactionManager，让 @Transactional
 * 默认走 MySQL 事务。需要 Neo4j 事务的场景再显式指定 transactionManager。
 */
@Configuration
public class TransactionConfig {

    @Bean
    @Primary
    public DataSourceTransactionManager dataSourceTransactionManager(DataSource dataSource) {
        return new DataSourceTransactionManager(dataSource);
    }
}
