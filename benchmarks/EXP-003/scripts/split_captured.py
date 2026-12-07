"""general log에서 뽑은 위치 SQL(base64, 호출 순서)을 조합 이름의 파일로 나눈다.

호출 순서: 위치(gangnam, hongcheon) → 반경(1000, 5000, 20000)
         → 변형(base, clcd, opennow, price-PDZ010000, price-HE1110000)

진단용으로 base 쿼리에서 위·경도 BETWEEN 두 줄만 뺀 변형(nobox)과 바깥 거리 조건만 뺀 변형(nodist)도 만든다.
애플리케이션 SQL이 아니다. Filter에서 거리 조건이 박스보다 먼저 평가되는지 시간으로 확인하는 데 쓴다.
- nobox ≈ base면 박스가 거리 계산 횟수를 줄이지 못한다는 뜻이다.
- nodist < base면 거리 계산 자체가 구분할 수 있을 만큼의 비용이라는 뜻이다(두 비교를 함께 봐야 결론이 선다).
인덱스를 추가한 뒤에만 쓰는 진단(diagnostic-after)도 만든다. 역시 애플리케이션 SQL이 아니다.
- innerdist: 바깥 거리 조건을 안쪽 WHERE의 박스 뒤로 옮긴 형태. 평가 순서를 바꾸면 얼마나 달라지는지 본다.
- force, innerdist-force: 강남 20km에서 옵티마이저가 고르지 않은 인덱스 범위 접근의 실제 비용을 본다.

사용: python -I split_captured.py captured.b64 ../sql
"""
import base64
import re
import sys
from pathlib import Path

src, out = Path(sys.argv[1]), Path(sys.argv[2])
location, diagnostic, after_only = out / "location", out / "diagnostic", out / "diagnostic-after"
for directory in (location, diagnostic, after_only):
    directory.mkdir(parents=True, exist_ok=True)

sqls = [base64.b64decode(line.strip()).decode("utf-8") for line in src.read_text().splitlines() if line.strip()]
# general_log를 읽은 SELECT 자체도 로그에 남으므로 애플리케이션 쿼리만 남긴다
sqls = [s for s in sqls if s.lstrip().startswith("SELECT ykiho")]

names = []
for loc in ("gangnam", "hongcheon"):
    for r in (1000, 5000, 20000):
        for v in ("base", "clcd", "opennow", "price-PDZ010000", "price-HE1110000"):
            names.append(f"{loc}-{r // 1000}km-{v}")
assert len(sqls) == len(names), (len(sqls), len(names))

for name, sql in zip(names, sqls):
    # 호출 순서와 내용이 맞는지 확인한다
    if name.endswith("-base"):
        assert "LIMIT 500" in sql and "cl_cd =" not in sql and " IN (" not in sql, name
    elif name.endswith("-clcd"):
        assert "cl_cd = '31'" in sql and "LIMIT 500" in sql, name
    elif name.endswith("-opennow"):
        assert "cl_cd IN (" in sql and "LIMIT" not in sql, name
    else:
        item = name.rsplit("-", 1)[1]
        assert f"p.npay_cd = '{item}'" in sql, name
    radius = int(name.split("-")[1].removesuffix("km")) * 1000
    assert re.search(rf"distance <= {radius}\b", sql), name
    text = sql.strip() + ";\n"
    (location / f"{name}.sql").write_text(text, encoding="utf-8", newline="\n")
    if name.endswith("-base"):
        nobox = "\n".join(line for line in text.splitlines() if " BETWEEN " not in line) + "\n"
        assert "BETWEEN" not in nobox
        (diagnostic / f"{name}-nobox.sql").write_text(nobox, encoding="utf-8", newline="\n")
        # 대조군: 박스는 두고 바깥 거리 조건만 뺀다. 거리 계산은 정렬 키로 박스 안 행에만 남는다.
        nodist = "\n".join(line for line in text.splitlines() if not line.startswith("WHERE distance <=")) + "\n"
        assert "distance <=" not in nodist
        (diagnostic / f"{name}-nodist.sql").write_text(nodist, encoding="utf-8", newline="\n")
        # 인덱스 추가 후에만: 거리 조건을 안쪽 WHERE의 박스 뒤로 옮긴 형태(innerdist)와 인덱스 강제(force)
        expr = re.search(r"(ST_Distance_Sphere\(.*?\)\)) AS distance", text).group(1)
        inner = []
        for line in nodist.splitlines():
            inner.append(line)
            if line.strip().startswith("AND longitude BETWEEN"):
                inner.append(f"      AND {expr} <= {radius}")
        innerdist = "\n".join(inner) + "\n"
        assert innerdist.count("ST_Distance_Sphere") == 2 and "distance <=" not in innerdist
        (after_only / f"{name}-innerdist.sql").write_text(innerdist, encoding="utf-8", newline="\n")
        if name == "gangnam-20km-base":
            hint = "FROM hospital FORCE INDEX (idx_hospital_snapshot_lat_lng)\n"
            for variant, sql_text in (("force", text), ("innerdist-force", innerdist)):
                forced = sql_text.replace("FROM hospital\n", hint)
                assert hint in forced
                (after_only / f"{name}-{variant}.sql").write_text(forced, encoding="utf-8", newline="\n")

print(f"{len(sqls)} location files, {len(list(diagnostic.glob('*.sql')))} diagnostic files")
