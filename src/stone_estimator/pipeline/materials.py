"""Material rules that apply before pricing.

Default substitution rule: a Corian (solid surface) spec is quoted as a
Carrara-look quartz equal, unless the job sets a per-job override.
"""

from pydantic import BaseModel

from stone_estimator.pipeline.models import MaterialCategory

CORIAN_SUBSTITUTE_NAME = "Carrara-look quartz"


class ResolvedMaterial(BaseModel):
    category: MaterialCategory
    name: str
    substituted: bool
    note: str | None = None


def is_corian_spec(specified_material: str | None) -> bool:
    return bool(specified_material) and "corian" in specified_material.lower()


def resolve_material(
    category: MaterialCategory,
    name: str,
    specified_material: str | None = None,
    override: bool = False,
) -> ResolvedMaterial:
    """Apply the Corian default rule.

    - Corian spec, no override: quote Carrara-look quartz as an equal.
    - Corian spec, override: keep the job's material as given.
    - Anything else: unchanged.
    """
    if is_corian_spec(specified_material) and not override:
        return ResolvedMaterial(
            category=MaterialCategory.QUARTZ,
            name=CORIAN_SUBSTITUTE_NAME,
            substituted=True,
            note=f"Offered as an equal to the specified {specified_material}.",
        )
    return ResolvedMaterial(category=category, name=name, substituted=False)
