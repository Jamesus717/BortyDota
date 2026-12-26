"""Share card alt text: parts joined as sentences, never a second end mark."""

import build_site as bs


def test_no_second_end_mark():
    assert bs.sentences("Which did better?", "10 quick questions", "Win rate.") == "Which did better? 10 quick questions. Win rate."
    assert bs.sentences("Go!", "Plain") == "Go! Plain."
