"""0.1.30: the stations are read again only when they change (131,000 callsigns made every click slow)."""
from datetime import datetime, timezone


def test_stations_cache_follows_every_change(tmp_path):
    from emelab import db
    p = tmp_path / "e.sqlite"
    D, other = db.DB(p), db.DB(p)
    D.upsert_station("IK0ABC", locator="jn61pm")
    D.commit()
    a = D.stations()
    assert [r["call"] for r in a] == ["IK0ABC"] and a[0]["locator"] == "JN61PM"
    a[0]["data"]["x"] = 1                                     # a caller changing its copy changes nothing else
    assert "x" not in D.stations()[0]["data"]
    other.upsert_station("DL7XYZ", locator="JO62")           # the WSJT-X listener writes from its own connection
    other.commit()
    assert [r["call"] for r in D.stations()] == ["DL7XYZ", "IK0ABC"]
    other.con.execute("UPDATE stations SET name = 'Ivan' WHERE call = 'IK0ABC'")
    other.commit()
    assert D.stations()[1]["name"] == "Ivan"
    D.delete_stations(["DL7XYZ"])
    assert [r["call"] for r in D.stations()] == ["IK0ABC"]
    D.clear_stations()
    assert D.stations() == []


def test_sun_today_same_answer_from_the_cache():
    from emelab import coach
    stn = {"lat": 41.65, "lon": 13.29, "height_m": 300}
    now = datetime(2026, 11, 29, 19, 7, tzinfo=timezone.utc)
    a = coach._sun_today(stn, now)
    b = coach._sun_today(stn, now.replace(minute=9))
    assert a == b and -90 < a[1] < 90


def test_highest_sun_and_moon_do_not_depend_on_the_moment_of_the_question():
    from emelab import astro, coach, ui_lna_cool
    stn = {"lat": 41.52, "lon": 13.29, "height_m": 100}
    suns, moons = set(), set()
    for h, m in ((1, 3), (4, 10), (7, 44)):                  # sampled every 30 minutes it said 11:10, 11:14, 11:18
        now = datetime(2026, 12, 24, h, m, tzinfo=timezone.utc)
        sun, moon = ui_lna_cool._best_times(stn, now)
        assert abs((coach._sun_today(stn, now)[0] - sun).total_seconds()) < 90
        suns.add(sun.replace(second=0, microsecond=0)); moons.add(moon.timestamp())
        assert astro.sky(sun, 41.52, 13.29, 100).sun.el >= astro.sky(now, 41.52, 13.29, 100).sun.el
    assert (max(suns) - min(suns)).total_seconds() <= 60 and max(moons) - min(moons) <= 60


def test_the_culmination_of_tomorrow_says_tomorrow(tmp_path):
    from emelab import coach, db
    D = db.DB(tmp_path / "t.sqlite")
    D.save_station(call="IZ0JNY", locator="JN61PM", lat=41.52, lon=13.29, height_m=100)
    for hour, words in ((8, "Il Sole culmina a "), (14, "Il Sole culmina domani a ")):
        s = [x["text"] for x in coach.suggestions(D, datetime(2026, 12, 25, hour, tzinfo=timezone.utc)) if "Sole culmina" in x["text"]]
        assert len(s) == 1 and s[0].startswith(words), s
