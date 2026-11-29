"""0.1.30: ADIF for LoTW and Club Log with only the QSOs not sent yet."""
from datetime import datetime, timezone


def test_adif_mode():
    from emelab.qsl_upload import adif_mode
    assert adif_mode("Q65", "60D") == ("MFSK", "Q65")
    assert adif_mode("Q65-60E", None) == ("MFSK", "Q65")
    assert adif_mode("MFSK", "Q65") == ("MFSK", "Q65")
    assert adif_mode("MFSK", "60D") == ("MFSK", "Q65")
    assert adif_mode("JT65", "C") == ("JT65", "C")
    assert adif_mode("CW", None) == ("CW", None)


def test_pending_mark_undo(tmp_path):
    from emelab import db, logbook, qsl_upload as qu
    D = db.DB(tmp_path / "e.sqlite")
    for k, call in enumerate(["OK1KIR", "DL7YC", "W5LUA"]):
        D.add_qso(utc=f"2026-11-2{k}T20:00:00Z", call=call, band="10G", mode="Q65", submode="60D",
                  locator="JO70", comment="test")
    qs = D.qsos()
    assert len(qu.pending(D, "lotw")) == 3
    txt = qu.adif(qu.pending(D, "lotw"), "IZ0JNY", "lotw")
    recs = logbook.parse_adif(txt)
    assert len(recs) == 3 and all(r["MODE"] == "MFSK" and r["SUBMODE"] == "Q65" and r["PROP_MODE"] == "EME"
                                  and r["BAND"] == "3cm" and "COMMENT" not in r for r in recs)
    qu.mark(D, "lotw", [q["id"] for q in qs[:2]], datetime(2026, 11, 29, 20, tzinfo=timezone.utc))
    assert [q["call"] for q in qu.pending(D, "lotw")] == ["W5LUA"]
    assert len(qu.pending(D, "clublog")) == 3                    # each service on its own
    assert qu.last_batch(D, "lotw") == ("2026-11-29T20:00:00Z", 2)
    assert qu.undo_last(D, "lotw") == 2 and len(qu.pending(D, "lotw")) == 3
