"""Base classes and reusable field types."""

from decimal import Decimal
from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


Code = Annotated[
    str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z0-9-]{2,16}$")
]


SealCode = Annotated[
    str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z0-9-]{4,32}$")
]


Text500 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


Password = Annotated[str, Field(min_length=10, max_length=128)]


Money = Annotated[
    Decimal,
    Field(max_digits=12, decimal_places=2),
    AfterValidator(lambda v: v.quantize(Decimal("0.01"))),
]

Text255 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
# The measuring range of the DS18B20 sensor.
Celsius = Annotated[float, Field(ge=-55, le=125)]


class In(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Patch(In):
    """Partial update: fields that are present must not be null."""

    @model_validator(mode="after")
    def check_no_nulls(self):
        if not self.model_fields_set:
            raise ValueError("не передано жодного поля")
        for key in self.model_fields_set:
            if getattr(self, key) is None:
                raise ValueError(f"{key} не може бути null")
        return self


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page[T](BaseModel):
    items: list[T]
    total: int


class ReasonIn(In):
    reason: Text500
