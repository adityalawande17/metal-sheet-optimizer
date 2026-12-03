"""Seeded synthetic orders, with complete families assigned to each split."""

from dataclasses import dataclass
from random import Random

from src.jobs import Part, Stock


DEFAULT_SEED = 20261204
GENERATOR_VERSION = 1


@dataclass(frozen=True)
class Family:
    name: str
    width_bounds: tuple[int, int]
    height_bounds: tuple[int, int]
    types: tuple[int, int]
    quantity: tuple[int, int]
    rotation_probability: float
    stock_adjustment: int = 0


# Dimensions here are nominal millimetres. The packers use tenths of a millimetre.
DEVELOPMENT = (
    Family("mixed_blanks", (170, 640), (150, 590), (8, 12), (1, 3), 0.65),
    Family("repeated_blanks", (190, 520), (190, 490), (3, 6), (4, 8), 0.40),
    Family("long_strips", (520, 1080), (55, 175), (6, 10), (1, 4), 0.35),
    Family("locked_grain", (210, 780), (165, 490), (7, 12), (1, 3), 0.0),
    Family("tight_stock", (280, 680), (250, 570), (7, 11), (2, 3), 0.55, -1),
)
HOLDOUT = (
    Family("tall_narrow", (90, 240), (570, 815), (9, 13), (1, 3), 0.25),
    Family("small_dense", (100, 300), (100, 310), (12, 17), (3, 5), 0.85),
    Family("large_panel", (480, 850), (370, 710), (5, 8), (2, 3), 0.45),
    Family("square_repeats", (250, 480), (250, 480), (3, 5), (5, 9), 0.5),
)
DEVELOPMENT_JOBS_PER_FAMILY = 16
HOLDOUT_JOBS_PER_FAMILY = 10


@dataclass(frozen=True)
class Job:
    job_id: str
    family: str
    seed: int
    parts: list[Part]
    stock: Stock


def generate_job(family: Family, index: int, seed: int) -> Job:
    rng = Random(seed)
    width_mm, height_mm = rng.choice(((1000, 850), (1200, 900), (1400, 1000)))
    width, height = width_mm * 10, height_mm * 10
    margin = rng.choice((50, 80, 100))
    gap = rng.choice((30, 50, 80, 100))
    usable_width, usable_height = width - 2 * margin, height - 2 * margin
    parts = []
    for part_index in range(rng.randint(*family.types)):
        # Keep individual parts feasible so failures exercise stock and packing.
        w = min(rng.randint(*family.width_bounds) * 10, usable_width)
        h = min(rng.randint(*family.height_bounds) * 10, usable_height)
        angles = (0, 90) if rng.random() < family.rotation_probability else (0,)
        quantity = rng.randint(*family.quantity)
        parts.extend(Part(f"P{part_index + 1:02}", copy, w, h, angles)
                     for copy in range(1, quantity + 1))
    area = sum(part.width * part.height for part in parts)
    # Budget sheets around 70% usable-area utilization, then vary stock pressure.
    denominator = 7 * usable_width * usable_height
    nominal_sheets = (10 * area + denominator - 1) // denominator
    sheets = max(1, nominal_sheets + rng.choice((0, 1, 2)) + family.stock_adjustment)
    stock = Stock("SYNTHETIC", "Synthetic steel", 10, width, height, sheets, margin, gap)
    return Job(f"{family.name}-{index:02}", family.name, seed, parts, stock)


def suite(split: str, seed: int = DEFAULT_SEED) -> list[Job]:
    if split == "development":
        families, count = DEVELOPMENT, DEVELOPMENT_JOBS_PER_FAMILY
    elif split == "holdout":
        families, count = HOLDOUT, HOLDOUT_JOBS_PER_FAMILY
    else:
        raise ValueError(f"Unknown benchmark split: {split}")
    seeds = Random(f"{GENERATOR_VERSION}:{split}:{seed}")
    return [generate_job(family, index, seeds.randrange(2**63))
            for family in families for index in range(1, count + 1)]
