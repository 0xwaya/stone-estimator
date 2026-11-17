from stone_estimator.pipeline.materials import CORIAN_SUBSTITUTE_NAME, resolve_material
from stone_estimator.pipeline.models import MaterialCategory


def test_corian_spec_defaults_to_carrara_look_quartz() -> None:
    result = resolve_material(
        MaterialCategory.OTHER, "Corian Example White", specified_material="Corian"
    )
    assert result.category is MaterialCategory.QUARTZ
    assert result.name == CORIAN_SUBSTITUTE_NAME
    assert result.substituted is True
    assert "Corian" in result.note


def test_corian_match_is_case_insensitive() -> None:
    result = resolve_material(MaterialCategory.OTHER, "x", specified_material="DuPont CORIAN")
    assert result.substituted is True


def test_corian_override_keeps_specified_material() -> None:
    result = resolve_material(
        MaterialCategory.OTHER, "Corian Glacier White", specified_material="Corian", override=True
    )
    assert result.category is MaterialCategory.OTHER
    assert result.name == "Corian Glacier White"
    assert result.substituted is False


def test_non_corian_unchanged() -> None:
    result = resolve_material(
        MaterialCategory.GRANITE, "Example Granite", specified_material="Granite"
    )
    assert result.category is MaterialCategory.GRANITE
    assert result.name == "Example Granite"
    assert result.substituted is False


def test_chevron_is_a_material_category() -> None:
    assert MaterialCategory("chevron") is MaterialCategory.CHEVRON
