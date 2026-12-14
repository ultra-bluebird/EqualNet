"""Advisory checks for EEG sensor frames, the affine-invariant covariance metric and registration error.

Design proposal. Raw recordings are host-local. This tool reads only the arrays the host names on the command
line, keeps nothing and sends nothing. Without arguments it runs on synthetic data only, which is not a head model
and is not evidence about any real recording. MNE-Python, pyRiemann, PhysioNet and BrainFlow data were not used.

Metric. For symmetric positive definite A and B the affine-invariant distance is the root of the sum of squared
natural logs of the generalized eigenvalues of B against A. It is symmetric, invariant under any invertible linear
map applied to both, invariant under inversion of both, and obeys the triangle inequality. The shrinkage
covariance follows the Ledoit-Wolf formula that scikit-learn uses, and is compared with scikit-learn when that is
installed.
Frames. A frame is three axis letters (R or L, A or P, S or I, one of each pair), units (mm, cm or m) and a declared
handedness. The determinant of the signed axis matrix gives the true handedness, and a declared handedness that
disagrees is reported. Two electrode sets in the same channel order are mirrored when a reflection fits them much
better than any rotation does.
Registration sweep. Moving each sensor by a random shift of standard deviation sd is imitated by re-weighting the
channels with a Gaussian kernel whose width is half the median nearest-neighbour spacing. It is a crude proxy for
a proper forward model. The root mean square distance between the original and the shifted covariance is reported
for each sd.

Usage:
  python bciframegeometrycheck.py [--data PATH --positions PATH]
DATA is a .npy array of channels by samples. POSITIONS is a .npy array of channels by 3 in millimetres.
Exit codes: 0 every check passed, 1 a check failed, 2 a usage or input error.
"""
import argparse
import math
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy import linalg

SEED = 20261213
DIRECTIONS = {"R": (1, 0, 0), "L": (-1, 0, 0), "A": (0, 1, 0), "P": (0, -1, 0), "S": (0, 0, 1), "I": (0, 0, -1)}
PAIRS = ({"R", "L"}, {"A", "P"}, {"S", "I"})
UNITS_MM = {"mm": 1.0, "cm": 10.0, "m": 1000.0}
MAXBYTES = 200_000_000


def checkspd(a) -> np.ndarray:
    a = np.asarray(a, dtype=float)
    if a.ndim != 2 or a.shape[0] != a.shape[1] or not np.all(np.isfinite(a)) or not np.allclose(a, a.T, rtol=1e-9, atol=1e-12):
        raise ValueError("a covariance must be a finite symmetric square matrix")
    if np.linalg.eigvalsh(a).min() <= 1e-12 * np.abs(a).max():
        raise ValueError("a covariance must be positive definite")
    return a


def airm(a, b) -> float:
    a, b = checkspd(a), checkspd(b)
    w = linalg.eigh(b, a, eigvals_only=True)
    if np.any(w <= 0):
        raise ValueError("the generalized eigenvalues must be positive")
    return float(np.sqrt(np.sum(np.log(w) ** 2)))


def ledoit_wolf(x) -> tuple:
    x = np.asarray(x, dtype=float)
    if x.ndim != 2 or x.shape[0] < 2 or x.shape[1] < 2 or not np.all(np.isfinite(x)):
        raise ValueError("need a finite array of at least 2 samples by 2 features")
    n, p = x.shape
    x = x - x.mean(axis=0)
    emp = x.T @ x / n
    x2 = x ** 2
    trace_terms = x2.sum(axis=0) / n
    mu = trace_terms.sum() / p
    beta = np.sum(x2.T @ x2)
    delta = np.sum((x.T @ x) ** 2) / n ** 2
    beta = 1.0 / (p * n) * (beta / n - delta)
    delta = (delta - 2.0 * mu * trace_terms.sum() + p * mu ** 2) / p
    beta = min(beta, delta)
    shrinkage = 0.0 if beta == 0 else beta / delta
    return (1 - shrinkage) * emp + shrinkage * mu * np.eye(p), float(shrinkage)


@dataclass(frozen=True)
class Frame:
    axes: str
    units: str
    handedness: str


def frame_matrix(frame: Frame) -> np.ndarray:
    letters = frame.axes
    if not (isinstance(letters, str) and len(letters) == 3 and all(c in DIRECTIONS for c in letters) and all(len(set(letters) & pair) == 1 for pair in PAIRS)):
        raise ValueError("axes must be three letters, one from each of R/L, A/P and S/I")
    return np.array([DIRECTIONS[c] for c in letters], dtype=float).T


def frame_problems(frame: Frame) -> list:
    problems = []
    try:
        true = "right" if np.linalg.det(frame_matrix(frame)) > 0 else "left"
        if frame.handedness != true:
            problems.append(f"declared {frame.handedness}-handed but the axes are {true}-handed")
    except ValueError as err:
        problems.append(str(err))
    if frame.units not in UNITS_MM:
        problems.append("units must be mm, cm or m")
    if frame.handedness not in ("right", "left"):
        problems.append("handedness must be right or left")
    return problems


def to_canonical_mm(points, frame: Frame) -> np.ndarray:
    if frame_problems(frame):
        raise ValueError("the frame is not consistent: " + "; ".join(frame_problems(frame)))
    return (frame_matrix(frame) @ np.asarray(points, dtype=float).T).T * UNITS_MM[frame.units]


def procrustes(p, q) -> dict:
    pc, qc = p - p.mean(axis=0), q - q.mean(axis=0)
    u, _, vt = np.linalg.svd(pc.T @ qc)
    best = u @ vt
    sign = 1.0 if np.linalg.det(best) >= 0 else -1.0
    rot = u @ np.diag([1.0, 1.0, sign]) @ vt

    def rms(r):
        return float(np.sqrt(np.mean(np.sum((pc @ r - qc) ** 2, axis=1))))

    return {"reflection": bool(np.linalg.det(best) < 0), "rms_best": rms(best), "rms_rotation": rms(rot)}


def is_mirrored(p, q) -> bool:
    res = procrustes(np.asarray(p, float), np.asarray(q, float))
    return res["reflection"] and res["rms_best"] < 0.5 * res["rms_rotation"]


def median_spacing(points) -> float:
    d = np.sqrt(((points[:, None, :] - points[None, :, :]) ** 2).sum(-1))
    return float(np.median(d[np.triu_indices(len(points), 1)]))


def unit_ratio(p, q) -> float:
    return median_spacing(np.asarray(q, float)) / median_spacing(np.asarray(p, float))


def unit_mismatch(p, q) -> bool:
    ratio = unit_ratio(p, q)
    return any(abs(math.log(ratio / f)) < 0.05 for f in (10, 100, 1000, 0.1, 0.01, 0.001))


def kernel_weights(new, old, width) -> np.ndarray:
    d2 = ((new[:, None, :] - old[None, :, :]) ** 2).sum(-1)
    w = np.exp(-d2 / (2 * width * width))
    return w / w.sum(axis=1, keepdims=True)


def nearest_spacing(points) -> float:
    d = np.sqrt(((points[:, None, :] - points[None, :, :]) ** 2).sum(-1))
    np.fill_diagonal(d, np.inf)
    return float(np.median(d.min(axis=1)))


def sweep(data, positions, sds, draws: int, seed: int = SEED) -> dict:
    data, positions = np.asarray(data, float), np.asarray(positions, float)
    if data.ndim != 2 or positions.shape != (data.shape[1], 3) or draws < 1 or any(s <= 0 for s in sds):
        raise ValueError("data must be samples by channels, positions channels by 3, with draws at least 1 and sds positive")
    width = 0.5 * nearest_spacing(positions)
    base, _ = ledoit_wolf(data @ kernel_weights(positions, positions, width).T)
    rng = np.random.default_rng(seed)
    out = {}
    for sd in sds:
        squares = []
        for _ in range(draws):
            moved = positions + rng.normal(0.0, sd, positions.shape)
            shifted, _ = ledoit_wolf(data @ kernel_weights(moved, positions, width).T)
            squares.append(airm(base, shifted) ** 2)
        out[sd] = math.sqrt(float(np.mean(squares)))
    return out


def layout(rng, channels: int = 16, radius: float = 90.0) -> np.ndarray:
    v = rng.normal(size=(channels, 3))
    v[:, 2] = np.abs(v[:, 2]) + 0.2
    return radius * v / np.linalg.norm(v, axis=1, keepdims=True)


def synthetic(rng, positions, samples: int = 2000) -> np.ndarray:
    d2 = ((positions[:, None, :] - positions[None, :, :]) ** 2).sum(-1)
    mix = np.exp(-d2 / (2 * 40.0 ** 2))
    return (mix @ rng.normal(size=(len(positions), samples)) + 0.5 * rng.normal(size=(len(positions), samples))).T


def randomspd(rng, size: int = 16) -> np.ndarray:
    m = rng.normal(size=(size, size))
    return m @ m.T + size * np.eye(size)


def rotation(rng) -> np.ndarray:
    q, r = np.linalg.qr(rng.normal(size=(3, 3)))
    q = q * np.sign(np.diag(r))
    return q if np.linalg.det(q) > 0 else q @ np.diag([1.0, 1.0, -1.0])


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Advisory EEG frame and covariance geometry checks.")
    parser.add_argument("--data")
    parser.add_argument("--positions")
    args = parser.parse_args(argv)
    rng = np.random.default_rng(SEED)
    results = []

    def expect(label, ok, detail=""):
        results.append(bool(ok))
        print(("pass " if ok else "FAIL ") + label + (f" ({detail})" if detail else ""))

    a, b, c = randomspd(rng), randomspd(rng), randomspd(rng)
    m = rng.normal(size=(16, 16)) + 4 * np.eye(16)
    expect("the distance is symmetric and zero on identical matrices", abs(airm(a, b) - airm(b, a)) < 1e-9 and airm(a, a) < 1e-9)
    expect("the distance is invariant under a congruence", abs(airm(m @ a @ m.T, m @ b @ m.T) - airm(a, b)) < 1e-6 * airm(a, b))
    expect("the distance is invariant under inversion", abs(airm(np.linalg.inv(a), np.linalg.inv(b)) - airm(a, b)) < 1e-6 * airm(a, b))
    triples = [(randomspd(rng), randomspd(rng), randomspd(rng)) for _ in range(100)]
    expect("the triangle inequality holds on 100 random triples", all(airm(x, z) <= airm(x, y) + airm(y, z) + 1e-9 for x, y, z in triples))
    x = rng.normal(size=(300, 16)) @ rng.normal(size=(16, 16))
    shrunk, shrinkage = ledoit_wolf(x)
    emp = np.cov(x, rowvar=False, bias=True)
    expect("shrinkage is in [0, 1], keeps the trace and gives a positive definite matrix", 0 <= shrinkage <= 1 and abs(np.trace(shrunk) - np.trace(emp)) < 1e-8 * np.trace(emp) and np.linalg.eigvalsh(shrunk).min() > 0, f"shrinkage {shrinkage:.4f}")
    try:
        from sklearn.covariance import ledoit_wolf as reference
        ref, ref_shrinkage = reference(x)
        expect("the shrinkage covariance matches scikit-learn", np.max(np.abs(ref - shrunk)) < 1e-8 and abs(ref_shrinkage - shrinkage) < 1e-8)
    except ImportError:
        print("skipped the scikit-learn comparison because scikit-learn is not installed")
    expect("the axes RAS are right-handed and LAS are left-handed", np.linalg.det(frame_matrix(Frame("RAS", "mm", "right"))) > 0 and np.linalg.det(frame_matrix(Frame("LAS", "mm", "right"))) < 0)
    expect("a declared handedness that disagrees with the axes is reported", bool(frame_problems(Frame("LAS", "mm", "right"))) and not frame_problems(Frame("LPS", "mm", "right")))
    expect("bad axes and units are refused", all(frame_problems(f) for f in (Frame("RLS", "mm", "right"), Frame("RAX", "mm", "right"), Frame("RAS", "feet", "right"))))
    positions = layout(rng)
    mirrored = positions * np.array([-1.0, 1.0, 1.0])
    rotated = positions @ rotation(rng).T + rng.normal(0, 0.5, positions.shape)
    expect("a mirrored copy of the layout is flagged", is_mirrored(positions, mirrored))
    expect("a rotated copy with 0.5 mm noise is not flagged", not is_mirrored(positions, rotated))
    expect("positions in metres against millimetres are flagged as a unit mismatch", unit_mismatch(positions, positions / 1000.0) and not unit_mismatch(positions, rotated))
    expect("a frame converts to canonical millimetres", np.allclose(to_canonical_mm(np.array([[1.0, 2.0, 3.0]]), Frame("LPS", "cm", "right")), [[-10.0, -20.0, 30.0]]))
    if args.data or args.positions:
        try:
            if not (args.data and args.positions):
                raise ValueError("give both --data and --positions")
            for name in (args.data, args.positions):
                if Path(name).stat().st_size > MAXBYTES:
                    raise ValueError(f"{name} is too large")
            data = np.load(args.data, allow_pickle=False).T
            pos = np.load(args.positions, allow_pickle=False)
        except (OSError, ValueError) as err:
            print(f"cannot use the supplied arrays: {err}", file=sys.stderr)
            return 2
        label = "host data"
    else:
        data, pos, label = synthetic(rng, positions), positions, "synthetic 16 channels"
    sds = (0.5, 1.0, 2.0, 4.0)
    curve = sweep(data, pos, sds, draws=60)
    print(f"registration sweep on {label}: sd in mm | root mean square affine-invariant distance")
    for sd, value in curve.items():
        print(f"{sd} | {value:.5f}")
    if label.startswith("synthetic"):
        expect("the distance rises with the registration sd", all(curve[s] < curve[t] for s, t in zip(sds, sds[1:])))
        expect("the distance is close to linear in sd for small shifts", 3.0 < curve[4.0] / curve[1.0] < 5.0, f"ratio {curve[4.0] / curve[1.0]:.2f}")
    expect("bad sweep inputs are refused", all(_raises(c) for c in (lambda: sweep(data, pos, (0.0,), 5), lambda: sweep(data, pos[:3], (1.0,), 5), lambda: airm(np.eye(3), -np.eye(3)), lambda: ledoit_wolf(np.ones((1, 3))))))
    failed = results.count(False)
    print("problems", failed)
    return 1 if failed else 0


def _raises(call) -> bool:
    try:
        call()
    except ValueError:
        return True
    return False


if __name__ == "__main__":
    sys.exit(main())
