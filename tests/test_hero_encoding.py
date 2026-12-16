import pandas as pd

from hero_encoding import DIRE_SLOTS, RADIANT_SLOTS, HeroBag, bag_column


def frame(radiant, dire, gold=1.0):
    row = dict(zip(RADIANT_SLOTS, radiant, strict=True)) | dict(zip(DIRE_SLOTS, dire, strict=True))
    return {**row, "gold": gold}


def test_bag_is_signed_and_ignores_the_slot():
    a = pd.DataFrame([frame([1, 2, 3, 4, 5], [6, 7, 8, 9, 10])])
    b = pd.DataFrame([frame([5, 4, 3, 2, 1], [10, 9, 8, 7, 6])])
    bag = HeroBag().fit(a)
    left, right = bag.transform(a), bag.transform(b)
    assert left[bag_column(1)].iloc[0] == 1 and left[bag_column(6)].iloc[0] == -1
    pd.testing.assert_frame_equal(left, right)
    assert not set(RADIANT_SLOTS + DIRE_SLOTS) & set(left.columns)
    assert "gold" in left.columns


def test_swapping_sides_negates_the_bag():
    a = pd.DataFrame([frame([1, 2, 3, 4, 5], [6, 7, 8, 9, 10])])
    swapped = pd.DataFrame([frame([6, 7, 8, 9, 10], [1, 2, 3, 4, 5])])
    bag = HeroBag().fit(a)
    columns = [bag_column(h) for h in bag.hero_ids_]
    assert (bag.transform(a)[columns].to_numpy() == -bag.transform(swapped)[columns].to_numpy()).all()


def test_hero_unseen_in_training_is_dropped():
    bag = HeroBag().fit(pd.DataFrame([frame([1, 2, 3, 4, 5], [6, 7, 8, 9, 10])]))
    out = bag.transform(pd.DataFrame([frame([99, 2, 3, 4, 5], [6, 7, 8, 9, 10])]))
    assert out[bag_column(1)].iloc[0] == 0
    assert bag_column(99) not in out.columns
