package dev.chhun.hospitalcompare.hospital.entity;

import static org.assertj.core.api.Assertions.assertThat;

import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.SQLException;
import java.sql.Statement;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.testcontainers.mysql.MySQLContainer;
import org.testcontainers.utility.DockerImageName;

/**
 * 위치 인덱스가 없던 기존 hospital 테이블에 새 코드가 뜨면 (snapshot_id, latitude, longitude) 인덱스가 생기는지 본다.
 * 다른 테스트는 모두 빈 DB에서 스키마를 새로 만들어 스키마 진화를 확인할 수 없다(NonpayPriceIndexEvolutionTest와 같은 방식).
 */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
class HospitalLocationIndexEvolutionTest {

	private static final MySQLContainer MYSQL = new MySQLContainer(DockerImageName.parse("mysql:8.4"));

	static {
		MYSQL.start();
		try (Connection connection = DriverManager.getConnection(MYSQL.getJdbcUrl(), MYSQL.getUsername(),
				MYSQL.getPassword()); Statement statement = connection.createStatement()) {
			// 인덱스 추가 전(main 4b11a4d) 로컬 DB의 hospital 그대로(SHOW CREATE TABLE, 2026-12-08)
			statement.execute("""
					create table hospital (
					    id bigint not null auto_increment,
					    address varchar(500),
					    cl_cd varchar(10),
					    cl_cd_nm varchar(100),
					    doctor_count int,
					    emdong_nm varchar(100),
					    established_date date,
					    latitude double,
					    longitude double,
					    name varchar(200) not null,
					    phone varchar(30),
					    sggu_cd varchar(10),
					    sggu_cd_nm varchar(100),
					    sido_cd varchar(10),
					    sido_cd_nm varchar(100),
					    snapshot_id bigint not null,
					    ykiho varchar(128) not null,
					    primary key (id),
					    constraint uk_hospital_ykiho_snapshot unique (ykiho, snapshot_id)
					) engine=InnoDB""");
		} catch (SQLException e) {
			throw new IllegalStateException(e);
		}
	}

	@DynamicPropertySource
	static void datasource(DynamicPropertyRegistry registry) {
		registry.add("spring.datasource.url", MYSQL::getJdbcUrl);
		registry.add("spring.datasource.username", MYSQL::getUsername);
		registry.add("spring.datasource.password", MYSQL::getPassword);
		registry.add("spring.jpa.hibernate.ddl-auto", () -> "update");
	}

	@Autowired
	JdbcTemplate jdbcTemplate;

	@Test
	void 기존_병원_테이블에_위치_인덱스가_스냅샷_위도_경도_순으로_생긴다() {
		List<String> columns = jdbcTemplate.queryForList("""
				select concat(seq_in_index, ':', column_name) from information_schema.statistics
				where table_schema = database() and table_name = 'hospital'
				  and index_name = 'idx_hospital_snapshot_lat_lng'
				order by seq_in_index
				""", String.class);

		assertThat(columns).containsExactly("1:snapshot_id", "2:latitude", "3:longitude");
	}

}
