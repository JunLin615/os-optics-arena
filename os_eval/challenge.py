"""The versioned challenge contract ``os-eval.challenge.v1``.

A challenge freezes everything a score depends on: the reference conditions (object conjugate, environment, weighted
wavelengths and fields), the submission rules, the numerical sampling, the hard constraints, the weighted score
components with their utility anchors and the engineering models' parameters. ``load_challenge`` validates a JSON
document against the models below (unknown keys are refused) and against the metric catalog, and returns it with the
SHA-256 of its canonical form, which every result records.

Component weights need not sum to one: the total is ``scale * sum(w_i u_i) / sum(w_i)``, so only their ratios matter.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from .catalog import METRICS

ROOT = Path(__file__).resolve().parents[1]

SCHEMA = "os-eval.challenge.v1"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class Wavelength(_Strict):
    wavelength_nm: float = Field(gt=200, lt=20000, description="Vacuum wavelength.")
    weight: float = Field(gt=0, description="Relative spectral weight (photon-count independent; normalized to sum 1).")


class FieldPoint(_Strict):
    # No "-": the evaluator names its sources OSEVAL-<field_id>[-P|-DL|-DM].
    field_id: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,31}$")
    angle_deg: float = Field(ge=0, lt=60, description="Object-space half-field angle in the design YZ plane.")
    weight: float = Field(gt=0)


class Conditions(_Strict):
    object_conjugate: Literal["INFINITE"]
    temperature_c: float = Field(gt=-273.15, lt=1000, default=20.0)
    pressure_pa: float = Field(ge=0, default=0.0, description="0: vacuum between the elements.")
    primary_wavelength_nm: float = Field(gt=200, lt=20000)
    wavelengths: tuple[Wavelength, ...] = Field(min_length=1)
    fields: tuple[FieldPoint, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _check(self):
        waves = [w.wavelength_nm for w in self.wavelengths]
        if len(set(waves)) != len(waves) or self.primary_wavelength_nm not in waves:
            raise ValueError("wavelengths must be distinct and include primary_wavelength_nm")
        ids = [f.field_id for f in self.fields]
        if any(name.upper() == "LENS" for name in ids):
            raise ValueError("field id LENS is reserved for the evaluator's lens component")
        if len(set(ids)) != len(ids):
            raise ValueError("field ids must be distinct")
        if self.fields[0].angle_deg != 0:
            raise ValueError("the first field must be the axis (angle 0): relative illumination is normalized to it")
        angles = [f.angle_deg for f in self.fields]
        if angles != sorted(angles) or len(set(angles)) != len(angles):
            raise ValueError("field angles must increase strictly")
        return self


class SubmissionRules(_Strict):
    image_observation_id: str = "image"
    material_table: str = Field(description="Path of the OSDES material table, relative to the repository root.")
    material_table_sha256: str = Field(pattern=r"^[0-9a-f]{64}$", description="SHA-256 of the table file's bytes.")
    max_lens_elements: int = Field(ge=1, le=40)
    surface_shapes: tuple[Literal["SPHERE", "PLANE"], ...] = Field(default=("SPHERE", "PLANE"), min_length=1)


class Sampling(_Strict):
    pupil_grid: int = Field(ge=5, le=129, description="Square entrance-pupil grid points across the paraxial pupil diameter (odd).")
    pupil_overfill: float = Field(ge=1.0, le=2.0, description="The grid extends to this multiple of the paraxial pupil radius; the stop clips it.")
    imaging_launch_grid: int = Field(ge=16, le=256, description="Rays per axis of the Engine's imaging analysis (doubled for its convergence check).")
    psf_samples: int = Field(ge=16, le=512, multiple_of=2, description="PSF map samples per axis of the Engine's imaging analysis (even).")
    mtf_frequencies_cyc_per_mm: tuple[float, ...] = Field(min_length=1)
    mtf_frequency_weights: tuple[float, ...] = Field(min_length=1)
    min_ray_fraction: float = Field(gt=0, le=1, default=0.25,
                                    description="Below this share of the pupil grid reaching the image, a field's image metrics are unavailable.")

    @field_validator("pupil_grid")
    @classmethod
    def _odd(cls, value):
        if value % 2 != 1:
            raise ValueError("pupil_grid must be odd so the grid contains the chief ray")
        return value

    @model_validator(mode="after")
    def _check(self):
        if len(self.mtf_frequency_weights) != len(self.mtf_frequencies_cyc_per_mm):
            raise ValueError("one weight per MTF frequency")
        if any(f <= 0 for f in self.mtf_frequencies_cyc_per_mm) or any(w <= 0 for w in self.mtf_frequency_weights):
            raise ValueError("MTF frequencies and weights must be positive")
        return self


class Constraint(_Strict):
    constraint_id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,47}$")
    metric: str
    min: float | None = None
    max: float | None = None

    @model_validator(mode="after")
    def _check(self):
        if self.metric not in METRICS:
            raise ValueError(f"unknown metric {self.metric!r}")
        if self.min is None and self.max is None:
            raise ValueError("a constraint needs min, max or both")
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("min exceeds max")
        return self


class Component(_Strict):
    component_id: Literal["image_quality", "size", "cost", "yield", "dfx"]
    metric: str
    weight: float = Field(gt=0)
    worst: float = Field(description="Metric value with utility 0 (and beyond it).")
    best: float = Field(description="Metric value with utility 1 (and beyond it).")

    @model_validator(mode="after")
    def _check(self):
        if self.metric not in METRICS:
            raise ValueError(f"unknown metric {self.metric!r}")
        if self.worst == self.best or not (math.isfinite(self.worst) and math.isfinite(self.best)):
            raise ValueError("worst and best must be finite and distinct")
        return self


class ToleranceModel(_Strict):
    samples: int = Field(ge=1, le=10000)
    seed: int = Field(ge=0, lt=2**63)
    distribution: Literal["UNIFORM"] = "UNIFORM"
    radius_fraction: float = Field(ge=0, description="Half width of the relative error of every curved surface radius.")
    center_thickness_mm: float = Field(ge=0)
    air_gap_mm: float = Field(ge=0)
    element_decenter_mm: float = Field(ge=0, description="Half width of each of x and y element decentre.")
    element_tilt_arcmin: float = Field(ge=0, description="Half width of each of the element tilts about x and y.")
    focus_compensator_mm: float = Field(ge=0, description="Largest image-plane refocus applied to each build.")
    criterion_metric: Literal["rms_spot_max_um"] = Field(
        description="Largest polychromatic RMS spot over the traced fields after the focus compensator.")
    criterion_max_um: float = Field(gt=0, description="A build passes when its criterion metric is at most this.")
    pupil_grid: int = Field(ge=5, le=65)

    @field_validator("pupil_grid")
    @classmethod
    def _odd(cls, value):
        if value % 2 != 1:
            raise ValueError("pupil_grid must be odd")
        return value


class CostModel(_Strict):
    glass_blank_allowance_mm: float = Field(ge=0, description="Added to the outline diameter and to the thickness of each blank.")
    glass_cost_per_g: float = Field(ge=0, description="CU per gram of N-BK7-equivalent blank (times the material price index).")
    surface_base: float = Field(ge=0)
    surface_plane_factor: float = Field(gt=0)
    surface_diameter_ref_mm: float = Field(gt=0)
    surface_diameter_exponent: float = Field(ge=0)
    surface_steepness_coefficient: float = Field(ge=0)
    cemented_interface: float = Field(ge=0)
    element_centering: float = Field(ge=0)
    mechanical_group_assembly: float = Field(ge=0)


class DfxModel(_Strict):
    profile: Literal["public-screening"] = "public-screening"
    families: tuple[Literal["DFM"], ...] = ("DFM",)


class ScoreRule(_Strict):
    scale: float = Field(gt=0, default=100.0)
    decimals: int = Field(ge=0, le=6, default=3)


class Reproduction(_Strict):
    total_abs: float = Field(gt=0, description="Largest |total difference| two runs may show and still reproduce.")
    metric_rel: float = Field(gt=0, description="Largest relative metric difference two runs may show.")


class Standard(_Strict):
    standard_id: Literal["OSDES"]
    version: str = Field(min_length=1)


class Challenge(_Strict):
    schema_: Literal[SCHEMA] = Field(alias="schema")
    challenge_id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{2,63}$")
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    status: Literal["development", "frozen"]
    title: str
    track: Literal["development", "portrait", "microscopy", "spectroscopy"]
    standard: Standard
    conditions: Conditions
    submission: SubmissionRules
    sampling: Sampling
    constraints: tuple[Constraint, ...]
    components: tuple[Component, ...] = Field(min_length=1)
    tolerance: ToleranceModel
    cost_model: CostModel
    dfx: DfxModel
    score: ScoreRule
    reproduction: Reproduction

    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True, strict=True)

    @model_validator(mode="after")
    def _check(self):
        ids = [c.constraint_id for c in self.constraints]
        if len(set(ids)) != len(ids):
            raise ValueError("constraint ids must be distinct")
        comps = [c.component_id for c in self.components]
        if len(set(comps)) != len(comps):
            raise ValueError("component ids must be distinct")
        return self


class LoadedChallenge:
    """A validated challenge, its canonical SHA-256, the path it was read from and its material table path."""

    def __init__(self, challenge: Challenge, sha256: str, path: Path | None, material_table_path: Path):
        self.challenge = challenge
        self.sha256 = sha256
        self.path = path
        self.material_table_path = material_table_path


def canonical_bytes(document) -> bytes:
    return json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def load_challenge(source, root: Path = ROOT) -> LoadedChallenge:
    """Read and validate a challenge from a path or a parsed JSON object. Raises ``ValueError`` naming the problem.

    Validation is strict: numbers must be JSON numbers, integers must be integers, strings must be strings, and NaN or
    Infinity are refused. The digest covers the canonical JSON of the whole document; the material table is bound to it
    through ``submission.material_table_sha256``, which must match the table file under ``root``.
    """
    path = None
    if isinstance(source, (str, Path)):
        path = Path(source)
        from .intake import parse_json_bytes
        try:
            document = parse_json_bytes(path.read_bytes())
        except (OSError, ValueError) as exc:
            raise ValueError(f"cannot read challenge {path}: {exc}") from None
    else:
        document = source
    if not isinstance(document, dict) or document.get("schema") != SCHEMA:
        raise ValueError(f"a challenge must be a JSON object with schema {SCHEMA!r}")
    try:
        data = canonical_bytes(document)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid challenge: {exc}") from None
    try:
        challenge = Challenge.model_validate_json(data)
    except ValidationError as exc:
        raise ValueError(f"invalid challenge: {exc}") from None
    table_path = (Path(root) / challenge.submission.material_table).resolve()
    if not table_path.is_relative_to(Path(root).resolve()) or not table_path.is_file():
        raise ValueError(f"material table {challenge.submission.material_table} is not a file in the repository")
    if hashlib.sha256(table_path.read_bytes()).hexdigest() != challenge.submission.material_table_sha256:
        raise ValueError("material_table_sha256 does not match the material table file")
    return LoadedChallenge(challenge, hashlib.sha256(data).hexdigest(), path, table_path)


def challenge_json_schema() -> dict:
    return Challenge.model_json_schema(by_alias=True)
