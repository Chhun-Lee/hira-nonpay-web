package dev.chhun.hospitalcompare.hospital.repository;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.ArrayList;
import java.util.List;
import java.util.Random;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import org.testcontainers.mysql.MySQLContainer;
import org.testcontainers.utility.DockerImageName;

/**
 * 반경 조회 SQL이 위치 인덱스의 범위 접근을 쓸 수 있는 형태인지 본다. 박스 조건을 함수로 감싸거나 빼면 실패한다.
 * <p>
 * 옵티마이저 선택은 비용 기반이라 후보 비율이 큰 입력(20km 박스가 데이터 범위 절반 이상)에서는 전체 스캔이 맞다.
 * 그래서 후보가 전체의 약 2%인 1km만 단정한다. 2026-12-08 MySQL 8.4.11에서 스냅샷당 50·500·5,000행,
 * 반경 1·5·20km, ANALYZE 유무를 새 컨테이너로 3회 돌려 선택이 모두 같았다(EXP-003).
 * 실제로 실행된 문장을 performance_schema에서 읽으려고 root로 접속하는 별도 컨테이너를 쓴다.
 */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class HospitalNearbyPlanTest {

	private static final MySQLContainer MYSQL = new MySQLContainer(DockerImageName.parse("mysql:8.4"))
			.withUsername("root");

	static {
		MYSQL.start();
	}

	@DynamicPropertySource
	static void datasource(DynamicPropertyRegistry registry) {
		registry.add("spring.datasource.url", MYSQL::getJdbcUrl);
		registry.add("spring.datasource.username", MYSQL::getUsername);
		registry.add("spring.datasource.password", MYSQL::getPassword);
	}

	@Autowired
	JdbcTemplate jdbcTemplate;

	@Test
	void 반경_1km_조회는_테이블_전체가_아니라_위치_인덱스_범위를_읽는다() {
		insertTwoSnapshots(500);
		HospitalQueryRepository repository = new HospitalQueryRepository(JdbcClient.create(jdbcTemplate));

		repository.findNearby(7, 37.5, 127.0, 1000, null, 500);

		// 전체 스캔 횟수, 첫 테이블 범위 접근 횟수, 인덱스 없이 스캔한 여부
		String counters = jdbcTemplate.queryForObject("""
				select concat('scan=', select_scan, ' range=', select_range, ' no_index=', no_index_used)
				from performance_schema.events_statements_history
				where sql_text like 'SELECT ykiho, name, cl_cd%'
				order by timer_end desc
				limit 1
				""", String.class);
		assertThat(counters).isEqualTo("scan=0 range=1 no_index=0");
	}

	/** 기준점 (37.5, 127.0) 주변 위도 ±0.25°, 경도 ±0.3°(약 55km × 53km)에 고르게 뿌린다. 두 스냅샷은 같은 좌표다. */
	private void insertTwoSnapshots(int perSnapshot) {
		List<Object[]> rows = new ArrayList<>();
		for (long snapshotId : new long[] {6, 7}) {
			Random random = new Random(42);
			for (int i = 0; i < perSnapshot; i++) {
				double latitude = 37.25 + random.nextDouble() * 0.5;
				double longitude = 126.7 + random.nextDouble() * 0.6;
				rows.add(new Object[] {snapshotId, "Y" + i, "병원" + i, latitude, longitude});
			}
		}
		jdbcTemplate.batchUpdate("""
				insert into hospital (snapshot_id, ykiho, name, cl_cd, latitude, longitude)
				values (?, ?, ?, '31', ?, ?)
				""", rows);
	}

}
