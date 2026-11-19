import pytest

from stone_estimator.pipeline.models import CustomerRelationship
from stone_estimator.pipeline.terms import (
    FIFTY_FIFTY,
    LUMP_SUM,
    SIXTY_FORTY,
    TermsKind,
    TermsTemplate,
    payment_schedule,
    select_terms,
    select_terms_for_job,
    terms_flags_for_job,
)


def amounts(total: int, template: TermsTemplate) -> list[int]:
    return [i.amount_cents for i in payment_schedule(total, template)]


def test_fifty_fifty_even() -> None:
    assert amounts(1_000_000, FIFTY_FIFTY) == [500_000, 500_000]


def test_fifty_fifty_odd_cent_goes_to_balance() -> None:
    # 1001 * 50 / 100 = 500.5 -> 501 (half up); balance absorbs: 500
    assert amounts(1001, FIFTY_FIFTY) == [501, 500]


def test_lump_sum() -> None:
    assert amounts(50_000, LUMP_SUM) == [50_000]


def test_sixty_forty() -> None:
    assert amounts(1_000_000, SIXTY_FORTY) == [600_000, 400_000]


def test_sixty_forty_rounding_balance_absorbs_remainder() -> None:
    # 12345 * 60 / 100 = 7407.0 -> 7407; balance 4938
    assert amounts(12_345, SIXTY_FORTY) == [7_407, 4_938]
    # 1 cent: deposit rounds to 1, balance 0
    assert amounts(1, SIXTY_FORTY) == [1, 0]


@pytest.mark.parametrize("total", [0, 1, 2, 3, 99, 101, 999_999, 1_234_567])
@pytest.mark.parametrize("template", [FIFTY_FIFTY, LUMP_SUM, SIXTY_FORTY])
def test_schedule_always_sums_to_total(total: int, template: TermsTemplate) -> None:
    assert sum(amounts(total, template)) == total


def test_negative_total_rejected() -> None:
    with pytest.raises(ValueError):
        payment_schedule(-1, FIFTY_FIFTY)


def test_template_percents_must_total_100() -> None:
    with pytest.raises(ValueError):
        TermsTemplate(kind=TermsKind.FIFTY_FIFTY, installments=[("a", 50), ("b", 40)])


def test_select_terms_default_is_fifty_fifty() -> None:
    assert select_terms(500_000) is FIFTY_FIFTY


def test_select_terms_thresholds() -> None:
    small, large = 100_000, 1_000_000  # test values only; real thresholds are tenant config
    assert select_terms(100_000, small, large) is LUMP_SUM
    assert select_terms(100_001, small, large) is FIFTY_FIFTY
    assert select_terms(999_999, small, large) is FIFTY_FIFTY
    assert select_terms(1_000_000, small, large) is SIXTY_FORTY


def test_select_terms_for_job_lump_sum_at_or_under_ten() -> None:
    assert (
        select_terms_for_job(
            10,
            80_000,
            small_job_max_sq_ft=10,
            customer_relationship=CustomerRelationship.NEW,
            is_contractor=True,
        )
        is LUMP_SUM
    )
    assert select_terms_for_job(10.0, 80_000, small_job_max_sq_ft=10) is LUMP_SUM
    assert select_terms_for_job(11, 80_000, small_job_max_sq_ft=10) is FIFTY_FIFTY


def test_new_contractor_is_sixty_forty() -> None:
    assert (
        select_terms_for_job(
            40,
            200_000,
            small_job_max_sq_ft=10,
            customer_relationship=CustomerRelationship.NEW,
            is_contractor=True,
        )
        is SIXTY_FORTY
    )


def test_repeat_customer_is_fifty_fifty_when_cutoff_unset() -> None:
    assert (
        select_terms_for_job(
            40,
            200_000,
            small_job_max_sq_ft=10,
            customer_relationship=CustomerRelationship.REPEAT,
            is_contractor=False,
        )
        is FIFTY_FIFTY
    )


def test_sq_ft_cutoff_is_strictly_greater() -> None:
    common = dict(
        total_cents=200_000,
        small_job_max_sq_ft=10,
        large_job_min_sq_ft=70,
        customer_relationship=CustomerRelationship.REPEAT,
    )
    assert select_terms_for_job(70, **common) is FIFTY_FIFTY
    assert select_terms_for_job(71, **common) is SIXTY_FORTY
    assert (
        select_terms_for_job(
            70,
            200_000,
            small_job_max_sq_ft=10,
            large_job_min_sq_ft=70,
            customer_relationship=CustomerRelationship.NEW,
            is_contractor=True,
        )
        is SIXTY_FORTY
    )


def test_repeat_customer_large_job_is_sixty_forty() -> None:
    assert (
        select_terms_for_job(
            120,
            200_000,
            small_job_max_sq_ft=10,
            large_job_min_sq_ft=100,
            customer_relationship=CustomerRelationship.REPEAT,
            is_contractor=False,
        )
        is SIXTY_FORTY
    )


def test_unset_relationship_defaults_to_fifty_fifty() -> None:
    assert (
        select_terms_for_job(40, 200_000, small_job_max_sq_ft=10, is_contractor=True) is FIFTY_FIFTY
    )


def test_large_job_cutoff_unset_flag_when_it_matters() -> None:
    flags = terms_flags_for_job(
        40,
        200_000,
        small_job_max_sq_ft=10,
        customer_relationship=CustomerRelationship.REPEAT,
        is_contractor=False,
    )
    assert "large_job_cutoff_unset" in {f.code for f in flags}
    assert any("needs_review: large-job cutoff unset" in f.message for f in flags)

    # New contractors are already 60/40, so the unset cutoff does not matter.
    flags = terms_flags_for_job(
        40,
        200_000,
        small_job_max_sq_ft=10,
        customer_relationship=CustomerRelationship.NEW,
        is_contractor=True,
    )
    assert "large_job_cutoff_unset" not in {f.code for f in flags}

    # Lump-sum jobs are not affected by the cutoff.
    flags = terms_flags_for_job(8, 50_000, small_job_max_sq_ft=10)
    assert flags == []
