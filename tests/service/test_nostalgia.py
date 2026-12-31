from service.nostalgia import age_fit, is_old, success_scores


def test_anciennete_minimum_dix_ans():
    assert not is_old(2018, 2026)
    assert is_old(2016, 2026)
    assert age_fit(2016, 2026) == 0.5
    assert age_fit(1995, 2026) == 1.0


def test_succes_meilleur_rang_popularite_ou_recette():
    scores = success_scores([(1, 10.0, 900_000_000), (2, 90.0, None), (3, 1.0, 1_000), (4, 2.0, None)])
    assert scores[1] == 1.0     # recette record
    assert scores[2] == 1.0     # très populaire
    assert scores[3] < 0.5 and scores[4] < 0.75
