"""Dubizzle sitemap titles -> our models, and which models are thin in our data (made-up titles)."""
from sa3arly import dzgap

XML = """<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://www.dubizzle.com.eg/en/ad/toyota-hilux-2027-manual-benzine-ID1.html</loc><lastmod>2026-11-30</lastmod></url>
<url><loc>https://www.dubizzle.com.eg/en/ad/toyota-hilux-2025-ID2.html</loc></url>
<url><loc>https://www.dubizzle.com.eg/en/ad/hyundai-elantra-ad-2020-fabrika-ID3.html</loc></url>
<url><loc>https://www.dubizzle.com.eg/en/ad/elantra-2019-hyundai-ID4.html</loc></url>
<url><loc>https://www.dubizzle.com.eg/en/ad/mercedes-benz-gle-450-2025-ID5.html</loc></url>
<url><loc>https://www.dubizzle.com.eg/en/ad/gle-450-2024-amg-ID6.html</loc></url>
<url><loc>https://www.dubizzle.com.eg/en/ad/%D8%AA%D9%88%D9%8A%D9%88%D8%AA%D8%A7-%D9%87%D8%A7%D9%8A%D9%84%D9%83%D8%B3-2023-ID7.html</loc></url>
<url><loc>https://www.dubizzle.com.eg/en/ad/land-rover-defender-2022-ID8.html</loc></url>
<url><loc>https://www.dubizzle.com.eg/en/ad/kia-unknownmodel-2021-ID9.html</loc></url>
<url><loc>https://www.dubizzle.com.eg/en/ad/selling-my-car-urgent-ID10.html</loc></url>
<url><loc>https://www.dubizzle.com.eg/en/vehicles/cars-for-sale/</loc></url>
</urlset>"""


def cat():
    c = dzgap.Catalog()
    for mk, mo in [("Toyota", "Hilux"), ("Toyota", "Corolla"), ("Hyundai", "Elantra AD"), ("Mercedes", "GLE 450"),
                   ("Land Rover", "Defender"), ("Kia", "Sportage")]:
        c.add(mk, mo)
    c.add_arabic({"toyota": "تويوتا", "hilux": "هايلكس", "hyundai": "هيونداي", "elantra": "النترا"})
    return c


def test_ads_reads_only_ad_links():
    a = dzgap.ads(XML)
    assert len(a) == 10
    assert a[0] == ("https://www.dubizzle.com.eg/en/ad/toyota-hilux-2027-manual-benzine-ID1.html", "toyota-hilux-2027-manual-benzine", "2026-11-30")
    assert a[6][1].startswith("تويوتا-")                     # percent-encoded Arabic titles are decoded


def test_parse_title():
    c = cat()
    assert dzgap.parse_title(c, "toyota-hilux-2027-manual-benzine") == ("Toyota", "Hilux", 2027)
    assert dzgap.parse_title(c, "hyundai-elantra-ad-2020-fabrika") == ("Hyundai", "Elantra AD", 2020)
    assert dzgap.parse_title(c, "elantra-2019-hyundai")[0] == "Hyundai"          # make written after the model
    assert dzgap.parse_title(c, "mercedes-benz-gle-450-2025") == ("Mercedes", "GLE 450", 2025)
    assert dzgap.parse_title(c, "gle-450-2024-amg") == ("Mercedes", "GLE 450", 2024)   # no make: unique model name
    assert dzgap.parse_title(c, "land-rover-defender-2022") == ("Land Rover", "Defender", 2022)
    assert dzgap.parse_title(c, "تويوتا-هايلكس-2023") == ("Toyota", "Hilux", 2023)   # Arabic title
    assert dzgap.parse_title(c, "هيونداى-إلنترا-2018") == ("Hyundai", "Elantra AD", 2018)   # other spellings, family name
    assert dzgap.parse_title(c, "تويوتا-بريوس-2015") == ("Toyota", None, 2015)       # a model we don't have
    assert dzgap.parse_title(c, "kia-unknownmodel-2021") == ("Kia", None, 2021)
    assert dzgap.parse_title(c, "selling-my-car-urgent") is None


def test_gap_lists_thin_models_without_links_by_default():
    c = cat()
    res = dzgap.gap(c, dzgap.ads(XML), {("Toyota", "Hilux"): 40, ("Mercedes", "GLE 450"): 1}, min_ads=2, max_ours=5)
    assert res["ads"] == 10 and res["no_make"] == 1 and res["no_model"] == 1
    thin = {(t["make"], t["model"]): t for t in res["thin"]}
    assert set(thin) == {("Hyundai", "Elantra AD"), ("Mercedes", "GLE 450")}      # Hilux: we already have 40
    assert thin[("Mercedes", "GLE 450")]["years"] == "2024–2025" and thin[("Mercedes", "GLE 450")]["ours"] == 1
    lines = dzgap.report(res)
    assert not any("dubizzle.com.eg" in l for l in lines)                         # no ad links in public logs
    assert any("dubizzle.com.eg" in l for l in dzgap.report(res, links=True))


def test_arabic_names_come_from_the_app():
    n = dzgap.arabic_names()
    assert n["hilux"] == "هايلكس" and n["toyota"] == "تويوتا" and len(n) > 100
