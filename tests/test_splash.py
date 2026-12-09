from emelab import __version__, i18n, splash


def test_splash_page_it_en():
    i18n.set_lang("it")
    it = splash.html(i18n.tr, "it")
    assert "data:image/jpeg;base64," in it and "EME<b>Lab</b>" in it and "v" + __version__ in it
    assert "avvio in corso…" in it and "PIANIFICA" in it and "Ivan De Cesaris, IZ0JNY" in it
    i18n.set_lang("en")
    try:
        en = splash.html(i18n.tr, "en")
    finally:
        i18n.set_lang("it")
    assert i18n.tr("avvio in corso…", "en") in en and "PLAN" in en and "Software designed by" in en
    assert "avvio" not in en and "microonde" not in en
