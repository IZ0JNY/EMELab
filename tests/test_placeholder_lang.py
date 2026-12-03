"""Streamlit's own placeholders are English («Choose options»): the Italian app gives its own, translated in English."""
from emelab import i18n


def _kw(name, lang, **kw):
    i18n.set_lang(lang)
    try:
        return i18n._call(lambda *a, **k: k, name, "Dove lo usi", ["a"], **kw)
    finally:
        i18n.set_lang("it")


def test_italian_placeholders():
    assert _kw("multiselect", "it", accept_new_options=True)["placeholder"] == "Scegli o aggiungi opzioni"
    assert _kw("selectbox", "it", accept_new_options=True)["placeholder"] == "Scegli o aggiungi un'opzione"
    assert _kw("multiselect", "it")["placeholder"] == "Scegli le opzioni"


def test_english_placeholders_and_own_ones_kept():
    assert _kw("multiselect", "en")["placeholder"] == "Choose options"
    assert _kw("selectbox", "en", accept_new_options=True)["placeholder"] == "Choose or add an option"
    assert _kw("multiselect", "it", placeholder="es. OK1KIR")["placeholder"] == "es. OK1KIR"
