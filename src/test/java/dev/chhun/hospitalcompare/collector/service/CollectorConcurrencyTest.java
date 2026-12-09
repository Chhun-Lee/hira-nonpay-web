package dev.chhun.hospitalcompare.collector.service;

import static com.github.tomakehurst.wiremock.client.WireMock.aResponse;
import static com.github.tomakehurst.wiremock.client.WireMock.equalTo;
import static com.github.tomakehurst.wiremock.client.WireMock.get;
import static com.github.tomakehurst.wiremock.client.WireMock.urlPathEqualTo;
import static com.github.tomakehurst.wiremock.core.WireMockConfiguration.wireMockConfig;
import static org.assertj.core.api.Assertions.assertThat;

import com.github.tomakehurst.wiremock.extension.ResponseDefinitionTransformerV2;
import com.github.tomakehurst.wiremock.http.ResponseDefinition;
import com.github.tomakehurst.wiremock.junit5.WireMockExtension;
import com.github.tomakehurst.wiremock.stubbing.ServeEvent;
import dev.chhun.hospitalcompare.TestcontainersConfiguration;
import dev.chhun.hospitalcompare.collector.dto.CollectResult;
import dev.chhun.hospitalcompare.collector.dto.DetailCollectResult;
import dev.chhun.hospitalcompare.collector.dto.NonpayCollectResult;
import java.io.IOException;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.RegisterExtension;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.context.annotation.Import;
import org.springframework.core.io.ClassPathResource;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;

/**
 * 심평원으로 동시에 나가는 요청이 서비스의 max-concurrency를 넘지 않는지 서버 쪽에서 센다.
 * 이 상한은 호출 하나가 아니라 수집 흐름 전체가 만든다. 오케스트레이션 스레드는 병렬 단계 밖에서만 순차로 호출하고,
 * 병렬 단계는 max-concurrency 크기의 고정 풀에서 작업마다 동기 호출을 하나씩 보낸다. 그래서 수집기를 통째로 돌려 확인한다.
 * 상한을 기본값(4)보다 작은 2로 두고 작업은 그보다 많이 만들어, 상한에 실제로 닿는 것까지 본다.
 */
@SpringBootTest(properties = {
		"hira.service-key=fake+Key/For==Test",
		"hira.hosp-info.max-concurrency=2",
		"hira.hosp-info.requests-per-second=1000",
		"hira.nonpay.max-concurrency=2",
		"hira.nonpay.requests-per-second=1000",
		"hira.detail.max-concurrency=2",
		"hira.detail.requests-per-second=1000",
		"hira.retry.initial-delay=5ms",
		"hira.retry.max-delay=20ms",
		"collector.num-of-rows=1",
		"collector.nonpay.num-of-rows=2",
		"collector.detail.num-of-rows=100",
		"collector.run-on-startup=false"})
@ActiveProfiles("collector")
@Import(TestcontainersConfiguration.class)
class CollectorConcurrencyTest {

	private static final int MAX_CONCURRENCY = 2;

	private static final InFlightCounter inFlight = new InFlightCounter(100);

	@RegisterExtension
	static WireMockExtension wireMock = WireMockExtension.newInstance()
			.options(wireMockConfig().dynamicPort().extensions(inFlight))
			.build();

	@DynamicPropertySource
	static void hiraBaseUrl(DynamicPropertyRegistry registry) {
		registry.add("hira.base-url", wireMock::baseUrl);
	}

	@Autowired
	HospitalCollector hospitalCollector;

	@Autowired
	NonpayCollector nonpayCollector;

	@Autowired
	DetailCollector detailCollector;

	@Autowired
	JdbcTemplate jdbcTemplate;

	@BeforeEach
	void setUp() {
		for (String table : List.of("hospital_detail", "hospital_subject", "nonpay_price", "nonpay_item",
				"nonpay_stat", "data_quality_issue", "hospital", "snapshot")) {
			jdbcTemplate.update("delete from " + table);
		}
		wireMock.resetAll();
		inFlight.reset();
	}

	@Test
	void 병원_목록_수집의_동시_요청은_서비스_동시_실행_수를_넘지_않는다() throws IOException {
		// 10건을 1건씩 요청해 1페이지(오케스트레이션) + 나머지 9페이지(풀)가 된다.
		stub("/hospInfoServicev2/getHospBasisList", Map.of(), "hosp-basis-list-total10.xml");

		CollectResult result = hospitalCollector.collect(null);

		assertThat(result.calls()).isEqualTo(10);
		assertThat(inFlight.max()).isEqualTo(MAX_CONCURRENCY);
	}

	@Test
	void 비급여_수집의_동시_요청은_서비스_동시_실행_수를_넘지_않는다() throws IOException {
		// 항목 코드·통계 3회(오케스트레이션) + 항목별 1페이지 2회(1차 풀) + ABZ010001 2페이지 1회(2차 풀)
		String base = "/nonPaymentDamtInfoService/";
		stub(base + "getNonPaymentItemCodeList2", Map.of(), "nonpay/item-codes.xml");
		stub(base + "getNonPaymentItemClcdList", Map.of(), "nonpay/stat-clcd.xml");
		stub(base + "getNonPaymentItemSidoCdList", Map.of(), "nonpay/stat-sido.xml");
		stub(base + "getNonPaymentItemHospList2", Map.of("itemCd", "ABZ010001"), "nonpay/hosp-list-ABZ010001-p1.xml");
		stub(base + "getNonPaymentItemHospList2", Map.of("itemCd", "HE1180000"), "nonpay/hosp-list-HE1180000.xml");

		NonpayCollectResult result = nonpayCollector.collect(List.of());

		assertThat(result.calls()).isEqualTo(6);
		assertThat(inFlight.max()).isEqualTo(MAX_CONCURRENCY);
	}

	@Test
	void 상세정보_수집의_동시_요청은_서비스_동시_실행_수를_넘지_않는다() throws IOException {
		// 병원급 4곳 × (세부정보 + 진료과목) = 풀 작업 8개
		insertHospitalList("Y-1", "Y-2", "Y-3", "Y-4");
		String base = "/MadmDtlInfoService2.8/";
		stub(base + "getDtlInfo2.8", Map.of(), "detail/dtl-info.xml");
		stub(base + "getDgsbjtInfo2.8", Map.of(), "detail/subjects.xml");

		DetailCollectResult result = detailCollector.collect(null);

		assertThat(result.calls()).isEqualTo(8);
		assertThat(inFlight.max()).isEqualTo(MAX_CONCURRENCY);
	}

	private void insertHospitalList(String... ykihos) {
		jdbcTemplate.update("""
				insert into snapshot (source, status, base_date, record_count)
				values ('HOSPITAL_LIST', 'ACTIVE', '2026-10-02', ?)
				""", ykihos.length);
		long snapshotId = jdbcTemplate.queryForObject(
				"select id from snapshot where source = 'HOSPITAL_LIST' and status = 'ACTIVE'", Long.class);
		for (String ykiho : ykihos) {
			jdbcTemplate.update(
					"insert into hospital (snapshot_id, ykiho, name, cl_cd, sggu_cd) values (?, ?, '가상병원', '21', '110001')",
					snapshotId, ykiho);
		}
	}

	private static void stub(String path, Map<String, String> query, String fixture) throws IOException {
		byte[] body = new ClassPathResource("fixtures/hira/" + fixture).getContentAsByteArray();
		var mapping = get(urlPathEqualTo(path));
		for (Map.Entry<String, String> entry : query.entrySet()) {
			mapping = mapping.withQueryParam(entry.getKey(), equalTo(entry.getValue()));
		}
		wireMock.stubFor(mapping.willReturn(aResponse()
				.withStatus(200)
				.withHeader("Content-Type", "application/xml;charset=UTF-8")
				.withBody(body)));
	}

	/**
	 * 서버의 요청 처리 스레드에서 응답을 잠시 붙잡아, 그동안 함께 처리 중인 요청 수의 최댓값을 센다.
	 * 변환은 요청마다 처리 스레드에서 동기로 불리므로 붙잡은 시간 동안 들어온 요청이 겹쳐 세진다.
	 */
	static final class InFlightCounter implements ResponseDefinitionTransformerV2 {

		private final long holdMillis;
		private final AtomicInteger current = new AtomicInteger();
		private final AtomicInteger max = new AtomicInteger();

		InFlightCounter(long holdMillis) {
			this.holdMillis = holdMillis;
		}

		@Override
		public ResponseDefinition transform(ServeEvent serveEvent) {
			max.accumulateAndGet(current.incrementAndGet(), Math::max);
			try {
				Thread.sleep(holdMillis);
			} catch (InterruptedException e) {
				Thread.currentThread().interrupt();
			} finally {
				current.decrementAndGet();
			}
			return serveEvent.getResponseDefinition();
		}

		@Override
		public String getName() {
			return "in-flight-counter";
		}

		void reset() {
			current.set(0);
			max.set(0);
		}

		int max() {
			return max.get();
		}

	}

}
