import io
import re
import zipfile
from dataclasses import replace
from datetime import datetime

import pytest

from nzstats.adapters.cpi.workbook import M, R, rels_of, xml_part
from nzstats.adapters.spi.adapter import SpiAdapter
from nzstats.adapters.spi.series import KEYS, PINNED, SHARES
from nzstats.domain import ErrorClass, IngestError, Point
from nzstats.pipeline.ingest import ingest_release
from nzstats.sources.release_page import classify_download
from nzstats.stats.periods import add_months
from nzstats.store import repo
from tests.spi_support import NOW, edited, files, page, seed_spi, without

PETROL = "spi.index.nsa.petrol"


def parse(source):
    return SpiAdapter().parse(page(), source)


def values(bundle, key):
    return {o.period: o.value for s in bundle.series if s.definition.key == key for o in s.observations}  # fmt: skip


def replace_member(raw: bytes, member: str, edit) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as z, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as w:  # fmt: skip
        for info in z.infolist():
            data = z.read(info)
            w.writestr(info, edit(data) if info.filename == member else data)
    return out.getvalue()


def printed_changes(raw: bytes) -> dict[str, dict[str, float]]:
    """Table 1.02, monthly percentage changes, read here without the program's own reader of shares."""
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        strings = [
            "".join(t.text or "" for t in si.iter(M + "t"))
            for si in xml_part(z, "xl/sharedStrings.xml").findall(M + "si")
        ]
        sheet = next(
            s for s in xml_part(z, "xl/workbook.xml").find(M + "sheets") if s.get("name") == "1.02"
        )
        rows = list(xml_part(z, rels_of(z)[sheet.get(R + "id")]).iter(M + "row"))
    months, out = {}, {}
    for row in rows:
        cells = {
            c.get("r").rstrip("0123456789"): strings[int(c.find(M + "v").text)]
            if c.get("t") == "s"
            else c.find(M + "v").text
            for c in row
            if c.find(M + "v") is not None
        }
        if not months and any(re.fullmatch(r"[A-Z][a-z]{2}-[0-9]{2}", v) for v in cells.values()):
            months = {
                k: datetime.strptime(v, "%b-%y").strftime("%Y-%m")
                for k, v in cells.items()
                if re.fullmatch(r"[A-Z][a-z]{2}-[0-9]{2}", v)
            }
        elif cells.get("B", "").startswith("SE"):
            out[cells["B"]] = {m: float(cells[k]) for k, m in months.items()}
    return out  # fmt: skip


def test_every_series_is_read_and_matches_figures_copied_by_hand_from_the_official_file():
    bundle = parse(files())
    assert {s.definition.key for s in bundle.series} == {*KEYS, *(f"spi.weight.{s}" for s in (*SHARES.values(), "total"))}  # fmt: skip
    assert bundle.warnings == ()
    for slug, value in {
        "food": 1388, "petrol": 1787, "domestic_air": 1772, "accommodation": 1958, "alcohol_tobacco": 1473, "diesel": 2660, "electricity": 1422, "gas": 1773, "international_air": 1327,
        "rents_flow": 1779, "rents_stock": 1812,
    }.items():  # fmt: skip
        assert values(bundle, f"spi.index.nsa.{slug}")["2026-11"] == value
    assert values(bundle, "spi.weight.food") == {"2026-11": 18.45}
    assert values(bundle, "spi.weight.total") == {"2026-11": 46.5}


def test_every_index_gives_the_monthly_changes_printed_in_the_official_workbook():
    """The workbook is a second official statement of the same figures: 13 months of changes for each part."""
    printed = printed_changes(files()["spi_workbook"])
    bundle, checked = parse(files()), 0
    for ref, slug in SHARES.items():
        level = values(bundle, f"spi.index.nsa.{slug}")
        for month, change in printed[ref].items():
            assert (level[month] / level[add_months(month, -1)] - 1) * 100 == pytest.approx(change, abs=0.0501), (slug, month)  # fmt: skip
            checked += 1
    assert checked == 130


def test_a_month_stats_nz_states_as_missing_stays_missing():
    air = values(parse(files()), "spi.index.nsa.domestic_air")
    assert "2020-03" in air and "2020-07" in air
    assert not {"2020-04", "2020-05", "2020-06"} & set(air)


def test_every_definition_says_it_is_only_a_part_of_the_cpi():
    assert all("not the CPI" in p.definition.definition for p in PINNED)


@pytest.mark.parametrize(
    ("source", "reason"),
    [
        (lambda: without("CPIM.SE9072020000"), "is not in the file"),
        (lambda: without("CPIM.SE9072020000", "2019.05"), "has a gap"),
        (lambda: without("CPIM.SE9072020000", "2026.11"), "does not include the reference month"),
        (lambda: edited('"CPIM.SE9072020000","2017.06",1000', '"CPIM.SE9072020000","2017.06",999'), "is on a different base"),
        (lambda: edited('"CPIM.SE9072020000","2026.11",1787', '"CPIM.SE9072020000","2026.11",-5'), "has an index that is not positive"),
        (lambda: edited('"CPIM.SE9072020000","2026.11",1787', '"CPIM.SE9072020000","2026.11",n/a'), "has a value that is not a number"),
        (lambda: edited('"CPIM.SE9072020000","2026.11",1787', '"CPIM.SE9072020000","2026.11",inf'), "has a value that is not a number"),
        (lambda: edited('"CPIM.SE9072020000","2026.10"', '"CPIM.SE9072020000","2026.11"'), "repeats a month"),
        (lambda: edited('"CPIM.SE9072020000","2026.10"', '"CPIM.SE9072020000","2026.13"'), "has a malformed period"),
        (lambda: edited('"CPIM.SE9072020000","2026.10"', '"CPIM.SE9072020000","2026.12"'), "has a month after the reference month"),
        (lambda: edited('"CPI Level 6 Items for New Zealand","Petrol"', '"CPI Level 6 Items for New Zealand","Petrol and diesel"'), "has different metadata"),
    ],
)  # fmt: skip
def test_a_damaged_series_is_left_out_alone_and_the_reason_is_recorded(source, reason):
    bundle = parse(source())
    assert {*KEYS} - {s.definition.key for s in bundle.series} == {PETROL}
    assert bundle.warnings == (f"{PETROL} left out: it {reason}",)


@pytest.mark.parametrize(
    "source",
    [
        lambda: without("CPIM.SE901"),
        lambda: without("CPIM.SE901AC"),
        lambda: without("CPIM.SE901PC", "2019.05"),
        # One index point on food moves the month by 0.07%: the official percentage no longer follows.
        lambda: edited('"CPIM.SE901","2026.11",1388', '"CPIM.SE901","2026.11",1390'),
        lambda: edited('"Series_reference","Period"', '"Period","Series_reference"'),
    ],
)
def test_the_release_is_refused_when_food_cannot_be_trusted(source):
    with pytest.raises(IngestError):
        parse(source())


def test_a_changed_header_is_a_layout_change():
    with pytest.raises(IngestError) as e:
        parse(edited('"STATUS"', '"Status"'))
    assert e.value.error_class is ErrorClass.LAYOUT_CHANGED


@pytest.mark.parametrize(
    "workbook",
    [
        None,
        b"not a zip",
        replace_member(files()["spi_workbook"], "xl/workbook.xml", lambda d: d.replace(b'name="1.02"', b'name="1.2"')),
    ],
)  # fmt: skip
def test_shares_are_optional_and_never_block_prices(workbook):
    source = files()
    if workbook is None:
        del source["spi_workbook"]
    else:
        source["spi_workbook"] = workbook
    bundle = parse(source)
    assert {s.definition.key for s in bundle.series} == set(KEYS)
    assert len(bundle.warnings) == 1 and "shares of the CPI basket unavailable" in bundle.warnings[0]  # fmt: skip


def test_lost_history_blocks_only_for_food_and_a_revision_is_reported():
    bundle = parse(files())
    old = {"1999-01": Point("", 1.0, None)}
    findings = SpiAdapter().validate(
        bundle, reference_period="2026-11",
        previous={"spi.index.nsa.food": old, PETROL: {**old, "2026-10": Point("", 1.0, None)}},
    )  # fmt: skip
    assert [(f.rule, f.severity) for f in findings] == [
        ("coverage", "error"),
        ("coverage", "warning"),
        ("revisions", "warning"),
    ]


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        ("selected-price-indexes-november-2026.csv", "spi_csv"),
        ("selected-price-indexes-november-2026-corrected.csv", "spi_csv"),
        ("selected-price-indexes-november-2026.xlsx", "spi_workbook"),
        ("selected-price-indexes-november-2026-notes.csv", None),
    ],
)
def test_downloads_are_recognised_by_exact_name(name, kind):
    assert classify_download(f"https://www.stats.govt.nz/assets/Uploads/x/{name}") == kind


def test_the_release_is_stored_once_and_a_late_workbook_only_adds_shares(rt, site):
    _, key, urls = seed_spi(rt, site)
    workbook = site.routes.pop(urls["spi_workbook"])
    site.routes[urls["spi_workbook"]] = (404, b"", "text/html")
    first = ingest_release(rt, key, now_fn=lambda: NOW)
    assert first.outcome == "ingested" and any("optional spi_workbook" in w for w in first.warnings)
    assert repo.latest_points(rt.conn, "spi.weight.food") == {}
    site.routes[urls["spi_workbook"]] = workbook
    assert ingest_release(rt, key, now_fn=lambda: NOW).outcome == "ingested"
    assert repo.latest_points(rt.conn, "spi.weight.food")["2026-11"].value == 18.45
    assert len(repo.list_vintages(rt.conn, "spi.index.nsa.food")) == 1
    assert repo.get_release(rt.conn, key)["status"] == "published"
    assert ingest_release(rt, key, now_fn=lambda: NOW).outcome == "unchanged"


def as_numbers(source, *, drop=None):
    """The file as Stats NZ wrote it for November 2025 and February 2026: 1960.10 became 1960.1 on its way through a spreadsheet."""
    lines = source["spi_csv"].decode().splitlines(keepends=True)
    kept = [re.sub(r'"([0-9]{4})\.10"', r'"\1.1"', x, count=1) for x in lines if not drop or f'"{drop}"' not in x]  # fmt: skip
    return source | {"spi_csv": "".join(kept).encode()}


def test_october_written_without_its_zero_is_still_october():
    source = as_numbers(files())
    assert b'"2025.1"' in source["spi_csv"] and b'"2025.10"' not in source["spi_csv"]
    assert [(s.definition.key, s.observations) for s in parse(source).series] == [(s.definition.key, s.observations) for s in parse(files()).series]  # fmt: skip


def test_a_short_october_never_stands_in_for_a_missing_january():
    with pytest.raises(IngestError, match="gap"):
        parse(as_numbers(files(), drop="2020.01"))
    source = files()
    source["spi_csv"] = source["spi_csv"].replace(b'"2020.01"', b'"2020.1"')
    with pytest.raises(IngestError, match="repeats a month"):
        parse(source)


RENTS = "spi.index.nsa.rents_stock"


def test_a_late_series_is_kept_short_and_does_not_hold_up_the_rest(rt, site):
    """December 2024 and February 2025: Stats NZ published the release with "NA" for the newest rents."""
    _, key, urls = seed_spi(rt, site)
    late = edited('"CPIM.SE9041S","2026.11",1812', '"CPIM.SE9041S","2026.11",NA')
    site.routes[urls["spi_csv"]] = (200, late["spi_csv"], "text/csv")
    out = ingest_release(rt, key, now_fn=lambda: NOW)
    assert out.outcome == "ingested" and any(f"{RENTS} does not end" in w for w in out.warnings)
    assert max(repo.latest_points(rt.conn, RENTS)) == "2026-10"
    assert max(repo.latest_points(rt.conn, "spi.index.nsa.food")) == "2026-11"


def test_food_must_reach_the_reference_month():
    bundle = parse(edited('"CPIM.SE9041S","2026.11",1812', '"CPIM.SE9041S","2026.11",NA'))
    short = [replace(s, observations=s.observations[:-1]) if s.definition.key == "spi.index.nsa.food" else s for s in bundle.series]  # fmt: skip
    found = SpiAdapter().validate(replace(bundle, series=tuple(short)), reference_period="2026-11", previous={})  # fmt: skip
    assert {(f.message.split()[0], f.severity) for f in found if f.rule == "reference"} == {("spi.index.nsa.food", "error"), (RENTS, "warning")}  # fmt: skip


def test_a_provisional_rent_is_read_and_marked():
    """April and May 2026 gave the newest rents the status "P"; in June the same months were final."""
    source = edited('"CPIM.SE9041S","2026.11",1812,"FINAL"', '"CPIM.SE9041S","2026.11",1812,"P"')
    rents = next(s for s in parse(source).series if s.definition.key == RENTS)
    assert rents.observations[-1].status == "provisional" and rents.observations[-1].value == 1812
