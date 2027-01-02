"""Loggen over forslagene til videre grenseføring, og målet på hvor godt de traff."""

import pytest

from ardig import suggestion_log


def test_score_counts_metres_until_the_suggestion_leaves_the_line():
    drawn = [(0, 0), (0, 100)]
    assert suggestion_log.score((0, 0), [(0, 20)], drawn) == pytest.approx((20, 0))
    hit, miss = suggestion_log.score((0, 0), [(0, 10), (10, 20)], drawn)
    assert hit == pytest.approx(11, abs=1)
    assert miss > 12


def test_what_goes_past_the_end_of_the_line_is_not_counted():
    assert suggestion_log.score((0, 0), [(0, 30)], [(0, 0), (0, 10)]) == pytest.approx((11, 0))


def test_rest_of_the_line_starts_where_the_attempt_was_made():
    line = [(0, 0), (0, 10), (10, 10)]
    assert suggestion_log.rest_of((0, 4), line) == [(0, 4), (0, 10), (10, 10)]
    assert suggestion_log.rest_of((5, 4), line) is None  # Punktet ble tatt bort.
    assert suggestion_log.rest_of((10, 10), line) is None  # Det kom ikke noe mer.


def test_credentials_are_left_out_of_the_layer_source():
    source = "crs=EPSG:25833&url=https://a.no/wmts&http-header:X-Esri-Authorization=Bearer%20abc&password=x"
    assert suggestion_log.without_credentials(source) == "crs=EPSG:25833&url=https://a.no/wmts"


def test_logs_can_be_put_after_each_other(tmp_path):
    suggestion_log.append(tmp_path / "a", {"linje": [1]})
    suggestion_log.append(tmp_path / "a", {"linje": [2]})
    file = tmp_path / "a" / suggestion_log.FILE
    file.write_text(file.read_text("utf-8") + '{"halv', "utf-8")
    assert [record["linje"] for record in suggestion_log.read([file, file])] == [[1], [2], [1], [2]]


def test_a_suggestion_that_was_removed_again_counts_as_drawn_by_the_user():
    attempt = {"godtatt": True, "vist": [[0, 20]]}
    assert suggestion_log.taken(attempt, [[0, 0], [0, 20], [0, 30]])
    assert not suggestion_log.taken(attempt, [[0, 0], [10, 20]])


def test_a_fork_where_neither_way_was_followed_is_counted():
    from ardig.suggestion_log import neither

    attempt = {"hale": [[0, 0]], "vist": [[10, 0]], "andre": [[0, 10]]}
    assert neither(attempt, [[-5, 0], [0, 0], [0, -10]]) is True
    assert neither(attempt, [[-5, 0], [0, 0], [0, 10]]) is False
    assert neither({"hale": [[0, 0]], "vist": [[10, 0]]}, [[-5, 0], [0, 0], [10, 0]]) is None


def test_each_colour_is_counted():
    from ardig.suggestion_log import by_colour

    attempt = {"hale": [[0, 0]], "vist": [[10, 0]], "godtatt": False, "valg": {"gul": [[10, 0]], "rosa": [[0, 10]]}}
    colours = by_colour([{"linje": [[-5, 0], [0, 0], [0, 10]], "forsok": [attempt]}])
    assert colours["gul"].made == 1 and colours["gul"].hit == 0 and colours["gul"].clicked == 1
    assert colours["rosa"].clicked_hit == 1 and colours["rosa"].chosen == 0
