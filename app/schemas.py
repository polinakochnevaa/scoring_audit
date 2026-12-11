"""Контракты API и допустимые параметры анализа."""
from typing import Literal, Annotated
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator, StringConstraints

Role = Literal['admin', 'analyst', 'validator', 'manager']


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Login(Input):
    email: str = Field(min_length=3, max_length=254)
    password: Annotated[str, StringConstraints(strip_whitespace=False), Field(min_length=1, max_length=256)]


class UserCreate(Login):
    full_name: str = Field(min_length=1, max_length=200)
    role: Role
    password: Annotated[str, StringConstraints(strip_whitespace=False), Field(min_length=12, max_length=256)]

    @field_validator('email')
    @classmethod
    def email_format(cls, value: str) -> str:
        if value.count('@') != 1 or not all(value.split('@')) or any(c.isspace() for c in value):
            raise ValueError('Некорректный email')
        return value.lower()


class UserUpdate(Input):
    full_name: str = Field(min_length=1, max_length=200)
    role: Role
    active: bool = True
    password: Annotated[str, StringConstraints(strip_whitespace=False), Field(min_length=12, max_length=256)] | None = None


FiniteFloat = Annotated[float, Field(allow_inf_nan=False)]
FeatureName = Annotated[str, Field(pattern=r'^feature_[a-z][a-z0-9_]{0,39}$')]


class LinearArtifact(Input):
    """Безопасное представление линейной модели: только данные, не исполняемый код."""
    kind: Literal['linear_logit']
    features: list[FeatureName] = Field(min_length=1, max_length=20)
    coef: list[FiniteFloat] = Field(min_length=1, max_length=20)
    intercept: FiniteFloat
    background: list[list[FiniteFloat]] = Field(min_length=2, max_length=500)

    @model_validator(mode='after')
    def dimensions(self):
        n = len(self.features)
        if len(set(self.features)) != n or len(self.coef) != n or any(len(row) != n for row in self.background):
            raise ValueError('Размерности признаков, коэффициентов и фона должны совпадать')
        return self


class ModelCreate(Input):
    name: str = Field(min_length=1, max_length=150)
    version: str = Field(min_length=1, max_length=50)
    description: str = Field(default='', max_length=5000)
    artifact: LinearArtifact | None = None


class Named(Input):
    title: str = Field(min_length=1, max_length=150)


class Description(Input):
    description: str = Field(max_length=5000)


class AuditSettings(Input):
    threshold: float = Field(default=0.5, ge=0, le=1)
    decision_source: Literal['threshold', 'recorded'] = 'threshold'
    target: Literal['repayment', 'default'] = 'repayment'
    max_dp: float = Field(default=0.15, ge=0, le=1)
    max_eo: float = Field(default=0.15, ge=0, le=1)
    min_auc: float = Field(default=0.65, ge=0, le=1)
    max_false_denial: float = Field(default=0.25, ge=0, le=1)
    max_false_approval: float = Field(default=0.40, ge=0, le=1)
    max_psi: float = Field(default=0.25, ge=0, le=10)
    max_drift: float = Field(default=0.10, ge=0, le=1)
    min_group_size: int = Field(default=20, ge=2, le=10000)


class AuditCreate(Named, AuditSettings):
    dataset_id: int = Field(gt=0)
    baseline_id: int | None = Field(default=None, gt=0)
    groups: list[str] = Field(default_factory=list, max_length=50)


class AuditUpdate(Named):
    conclusion: str = Field(default='', max_length=10000)
