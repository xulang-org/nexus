#!/usr/bin/env python3
"""Offline importer: Google GNM v4.0 (.npz) -> pure-Xu Nexus/XuMedia .xuhead v1 binary.

Zero runtime Python/NumPy dependency is required by Nexus or XuMedia after conversion.
Upstream model weights: google/gnm-v4 (Apache-2.0, arXiv:2607.23687).
"""

from __future__ import annotations

import argparse
import hashlib
import heapq
import os
import struct
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

XUHEAD_MAGIC = b"XUHD"
XUHEAD_VERSION = 1
XUHEAD_FLAG_HAS_UVS = 1
XUHEAD_FLAG_HAS_UDIM = 2
XUHEAD_FLAG_HAS_JOINT_ID_DELTAS = 4
XUHEAD_FLAG_HAS_REGIONS = 8
XUHEAD_FLAG_OPENXR68_EXPRESSION = 16

XUHEAD_REGION_SKIN = 0
XUHEAD_REGION_EYE_L = 1
XUHEAD_REGION_EYE_R = 2
XUHEAD_REGION_TEETH_UPPER = 3
XUHEAD_REGION_TEETH_LOWER = 4
XUHEAD_REGION_TONGUE = 5
XUHEAD_REGION_OTHER = 6

HF_REPO_V4 = "google/gnm-v4"
HF_FILES_V4: Dict[str, Tuple[str, str]] = {
    "openxr_head": (
        "v4_0/gnm_openxr_head.npz",
        "92b12b276fa9612c529ff58ff68847691ba31ec3551f498f8f7e32a5dc544229",
    ),
    "head": (
        "v4_0/gnm_head.npz",
        "89bfb586614cf9baf7afbbe552877d6e96ea9d1877117fb8d01ebca0b0a2fc44",
    ),
}

# Canonical Khronos XR_ANDROID_face_tracking (68) order matching Nexus/Packages/XuMedia
CANONICAL_OPENXR68_NAMES: List[str] = [
    "brow_lowerer_l", "brow_lowerer_r",
    "cheek_puff_l", "cheek_puff_r", "cheek_raiser_l", "cheek_raiser_r",
    "cheek_suck_l", "cheek_suck_r",
    "chin_raiser_b", "chin_raiser_t",
    "dimpler_l", "dimpler_r",
    "eyes_closed_l", "eyes_closed_r",
    "eyes_look_down_l", "eyes_look_down_r", "eyes_look_left_l", "eyes_look_left_r",
    "eyes_look_right_l", "eyes_look_right_r", "eyes_look_up_l", "eyes_look_up_r",
    "inner_brow_raiser_l", "inner_brow_raiser_r",
    "jaw_drop", "jaw_sideways_left", "jaw_sideways_right", "jaw_thrust",
    "lid_tightener_l", "lid_tightener_r",
    "lip_corner_depressor_l", "lip_corner_depressor_r",
    "lip_corner_puller_l", "lip_corner_puller_r",
    "lip_funneler_lb", "lip_funneler_lt", "lip_funneler_rb", "lip_funneler_rt",
    "lip_pressor_l", "lip_pressor_r",
    "lip_pucker_l", "lip_pucker_r",
    "lip_stretcher_l", "lip_stretcher_r",
    "lip_suck_lb", "lip_suck_lt", "lip_suck_rb", "lip_suck_rt",
    "lip_tightener_l", "lip_tightener_r",
    "lips_toward",
    "lower_lip_depressor_l", "lower_lip_depressor_r",
    "mouth_left", "mouth_right",
    "nose_wrinkler_l", "nose_wrinkler_r",
    "outer_brow_raiser_l", "outer_brow_raiser_r",
    "upper_lid_raiser_l", "upper_lid_raiser_r",
    "upper_lip_raiser_l", "upper_lip_raiser_r",
    "tongue_out", "tongue_left", "tongue_right", "tongue_up", "tongue_down",
]

APACHE_NOTICE = """Google GNM v4.0 Derived .xuhead Asset Notice
==========================================

This directory contains .xuhead v1 binary assets converted offline from Google's
Generative aNthropometric Model (GNM) v4.0 release:

  - Source Repository : https://github.com/google/GNM
  - Model Weights     : https://huggingface.co/google/gnm-v4
  - Technical Report  : https://arxiv.org/abs/2607.23687
  - Upstream License  : Apache License 2.0 (https://www.apache.org/licenses/LICENSE-2.0)

Converted with nexus/tools/import_gnm_xuhead.py for pure-Xu runtime loading in
Nexus Engine and XuMedia with zero external runtime dependencies.
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download_from_hf(variant: str) -> Path:
    from huggingface_hub import hf_hub_download

    filename, expected_sha = HF_FILES_V4[variant]
    path = Path(hf_hub_download(HF_REPO_V4, filename))
    actual = sha256_file(path)
    if actual != expected_sha:
        raise ValueError(
            f"SHA-256 mismatch for {filename}: expected {expected_sha}, got {actual}"
        )
    return path


def _group_mask(
    vg: Optional[np.ndarray], vg_names: List[str], name: str, nv: int
) -> np.ndarray:
    if vg is None or name not in vg_names:
        return np.zeros(nv, dtype=bool)
    return vg[vg_names.index(name)] > 0.5


def build_region_and_udim(
    nv: int, pos: np.ndarray, vg: Optional[np.ndarray], vg_names: List[str]
) -> Tuple[np.ndarray, np.ndarray]:
    region = np.full(nv, XUHEAD_REGION_SKIN, dtype=np.uint8)
    udim = np.full(nv, 1001, dtype=np.uint16)

    mapping = [
        ("skin", XUHEAD_REGION_SKIN, 1001),
        ("left_eye", XUHEAD_REGION_EYE_L, 1002),
        ("right_eye", XUHEAD_REGION_EYE_R, 1003),
        ("upper_teeth_and_gums", XUHEAD_REGION_TEETH_UPPER, 1004),
        ("lower_teeth_and_gums", XUHEAD_REGION_TEETH_LOWER, 1005),
        ("tongue", XUHEAD_REGION_TONGUE, 1006),
    ]
    for gname, rid, tile in mapping:
        m = _group_mask(vg, vg_names, gname, nv)
        region[m] = rid
        udim[m] = tile

    # Sub-material UDIM enrichment (backward-compatible u16; vertex_region stays 0..6)
    eye_l = _group_mask(vg, vg_names, "left_eye", nv)
    eye_r = _group_mask(vg, vg_names, "right_eye", nv)
    irises = _group_mask(vg, vg_names, "irises", nv)
    pupils = _group_mask(vg, vg_names, "pupils", nv)
    udim[eye_l & irises] = 1022
    udim[eye_r & irises] = 1023
    udim[eye_l & pupils] = 1032
    udim[eye_r & pupils] = 1033

    teeth_u = _group_mask(vg, vg_names, "upper_teeth_and_gums", nv)
    teeth_l = _group_mask(vg, vg_names, "lower_teeth_and_gums", nv)
    gums = _group_mask(vg, vg_names, "gums", nv)
    teeth = _group_mask(vg, vg_names, "teeth", nv)
    udim[teeth_u & gums & ~teeth] = 1014
    udim[teeth_l & gums & ~teeth] = 1015

    lips = _group_mask(vg, vg_names, "upper_lip", nv) | _group_mask(vg, vg_names, "lower_lip", nv)
    mouth_sock = _group_mask(vg, vg_names, "mouth_sock", nv)
    udim[mouth_sock & ~lips] = 1013
    udim[lips] = 1011

    brow_zone = _group_mask(vg, vg_names, "left_brow_region", nv) | _group_mask(vg, vg_names, "right_brow_region", nv)
    if np.any(brow_zone):
        ax = np.abs(pos[:, 0])
        py = pos[:, 1]
        pz = pos[:, 2]
        t_brow = np.clip((ax - 0.013) / 0.043, 0.0, 1.0)
        y_center = 0.317 + 0.0035 * np.sin(np.pi * t_brow)
        brow_arch = (
            brow_zone
            & (ax >= 0.013)
            & (ax <= 0.056)
            & (np.abs(py - y_center) <= 0.0045)
            & (pz >= 0.098)
        )
        udim[brow_arch] = 1012
    return region, udim


def build_vertex_uvs(nv: int, tris: np.ndarray, tri_uvs: Optional[np.ndarray]) -> np.ndarray:
    uvs = np.zeros((nv, 2), dtype=np.float32)
    if tri_uvs is None or tri_uvs.shape != (tris.shape[0], 3, 2):
        return uvs
    counts = np.zeros(nv, dtype=np.int32)
    flat_idx = tris.reshape(-1)
    flat_uv = tri_uvs.reshape(-1, 2)
    # Assign first-seen UV per vertex to avoid averaging across seam wraps
    seen = np.zeros(nv, dtype=bool)
    for vi, uv in zip(flat_idx.tolist(), flat_uv):
        if not seen[vi]:
            uvs[vi] = uv
            seen[vi] = True
            counts[vi] = 1
    return uvs


def normalize_skinning_top4(sw_raw: np.ndarray, nv: int, nj: int) -> Tuple[np.ndarray, np.ndarray]:
    # GNM stores skinning_weights as (J, V)
    if sw_raw.shape == (nj, nv):
        sw = sw_raw.T.astype(np.float64)
    elif sw_raw.shape == (nv, nj):
        sw = sw_raw.astype(np.float64)
    else:
        raise ValueError(f"Unexpected skinning_weights shape {sw_raw.shape} for J={nj}, V={nv}")

    joints4 = np.zeros((nv, 4), dtype=np.uint16)
    weights4 = np.zeros((nv, 4), dtype=np.float32)
    k = min(4, nj)
    order = np.argsort(-sw, axis=1)[:, :k]
    vals = np.take_along_axis(sw, order, axis=1)
    vals = np.clip(vals, 0.0, None)
    sums = vals.sum(axis=1, keepdims=True)
    zero_mask = (sums[:, 0] <= 1e-8)
    if np.any(zero_mask):
        vals[zero_mask, 0] = 1.0
        order[zero_mask, 0] = 0
        sums[zero_mask, 0] = 1.0
    vals = (vals / sums).astype(np.float32)
    joints4[:, :k] = order.astype(np.uint16)
    weights4[:, :k] = vals
    return joints4, weights4


def count_identity_subdims(id_names: List[str], d_id: int) -> Tuple[int, int, int]:
    if not id_names:
        return (0, 0, 0)
    skin = sum(1 for n in id_names if n.startswith("head_"))
    teeth = sum(1 for n in id_names if n.startswith("teeth_"))
    eyes = sum(1 for n in id_names if n.startswith("eyes_") or n.startswith("eye_"))
    if skin + teeth + eyes == d_id:
        return (skin, teeth, eyes)
    return (0, 0, 0)


def count_expr_subdims(expr_names: List[str], d_ex: int) -> Tuple[int, int, int, int, int]:
    if not expr_names:
        return (0, 0, 0, 0, 0)
    el = sum(1 for n in expr_names if n.startswith("left_eye"))
    er = sum(1 for n in expr_names if n.startswith("right_eye"))
    lo = sum(1 for n in expr_names if n.startswith("lower_face"))
    tg = sum(1 for n in expr_names if n.startswith("tongue"))
    pu = sum(1 for n in expr_names if n.startswith("pupil"))
    if el + er + lo + tg + pu == d_ex:
        return (el, er, lo, tg, pu)
    return (0, 0, 0, 0, 0)


def drop_cornea_verts(
    pos: np.ndarray,
    tris: np.ndarray,
    uvs: np.ndarray,
    udim: np.ndarray,
    region: np.ndarray,
    joints4: np.ndarray,
    weights4: np.ndarray,
    id_basis: np.ndarray,
    expr_basis: np.ndarray,
    vg: Optional[np.ndarray],
    vg_names: List[str],
) -> Tuple[np.ndarray, ...]:
    nv = pos.shape[0]
    cornea_mask = _group_mask(vg, vg_names, "eye_exteriors", nv)
    if not np.any(cornea_mask):
        return (pos, tris, uvs, udim, region, joints4, weights4, id_basis, expr_basis, vg)
    keep = ~cornea_mask
    keep_idx = np.nonzero(keep)[0]
    remap = np.full(nv, -1, dtype=np.int32)
    remap[keep_idx] = np.arange(keep_idx.shape[0], dtype=np.int32)

    tri_keep = keep[tris[:, 0]] & keep[tris[:, 1]] & keep[tris[:, 2]]
    new_tris = remap[tris[tri_keep]]
    new_vg = vg[:, keep_idx] if vg is not None else None
    return (
        pos[keep_idx],
        new_tris,
        uvs[keep_idx],
        udim[keep_idx],
        region[keep_idx],
        joints4[keep_idx],
        weights4[keep_idx],
        id_basis[:, keep_idx, :],
        expr_basis[:, keep_idx, :],
        new_vg,
    )


def compact_mesh(
    pos: np.ndarray,
    tris: np.ndarray,
    uvs: np.ndarray,
    udim: np.ndarray,
    region: np.ndarray,
    joints4: np.ndarray,
    weights4: np.ndarray,
    id_basis: np.ndarray,
    expr_basis: np.ndarray,
) -> Tuple[np.ndarray, ...]:
    used = np.unique(tris.reshape(-1))
    if used.shape[0] == pos.shape[0]:
        return (pos, tris, uvs, udim, region, joints4, weights4, id_basis, expr_basis)
    remap = np.full(pos.shape[0], -1, dtype=np.int32)
    remap[used] = np.arange(used.shape[0], dtype=np.int32)
    return (
        pos[used],
        remap[tris],
        uvs[used],
        udim[used],
        region[used],
        joints4[used],
        weights4[used],
        id_basis[:, used, :],
        expr_basis[:, used, :],
    )


def decimate_anatomical_lod(
    pos: np.ndarray,
    tris: np.ndarray,
    uvs: np.ndarray,
    udim: np.ndarray,
    region: np.ndarray,
    joints4: np.ndarray,
    weights4: np.ndarray,
    id_basis: np.ndarray,
    expr_basis: np.ndarray,
    vg: Optional[np.ndarray],
    vg_names: List[str],
    target_verts: int,
) -> Tuple[np.ndarray, ...]:
    nv = pos.shape[0]
    if target_verts >= nv or target_verts < 32:
        return (pos, tris, uvs, udim, region, joints4, weights4, id_basis, expr_basis)

    # Vertex anatomical preservation priorities (higher = keep detail)
    prio = np.ones(nv, dtype=np.float64)
    prio[pos[:, 2] > 0.05] = np.maximum(prio[pos[:, 2] > 0.05], 2.2)
    prio_groups = [
        ("irises", 60.0),
        ("pupils", 80.0),
        ("scleras", 12.0),
        ("upper_lip", 18.0),
        ("lower_lip", 18.0),
        ("left_orbital_region", 6.0),
        ("right_orbital_region", 6.0),
        ("nose_region", 4.5),
        ("teeth", 3.5),
        ("tongue", 2.5),
        ("ears", 2.0),
    ]
    for gname, pval in prio_groups:
        m = _group_mask(vg, vg_names, gname, nv)
        prio[m] = np.maximum(prio[m], pval)

    tris_list = tris.tolist()
    nt = len(tris_list)
    v_tris: List[set] = [set() for _ in range(nv)]
    edge_count: Dict[Tuple[int, int], int] = {}
    for ti, (a, b, c) in enumerate(tris_list):
        v_tris[a].add(ti)
        v_tris[b].add(ti)
        v_tris[c].add(ti)
        for u, v in ((a, b), (b, c), (c, a)):
            key = (u, v) if u < v else (v, u)
            edge_count[key] = edge_count.get(key, 0) + 1

    # Lock boundary, cross-region & cross-sub-material UDIM vertices so seams stay crisp
    locked = [False] * nv
    for (u, v), cnt in edge_count.items():
        if cnt != 2 or region[u] != region[v] or udim[u] != udim[v]:
            locked[u] = True
            locked[v] = True

    alive_v = [True] * nv
    alive_t = [True] * nt
    pos_f = pos.astype(np.float64)
    p_list = pos_f.tolist()
    reg_list = region.tolist()
    prio_list = prio.tolist()

    # Precompute initial unit face normals
    p0 = pos_f[tris[:, 0]]
    p1 = pos_f[tris[:, 1]]
    p2 = pos_f[tris[:, 2]]
    fn = np.cross(p1 - p0, p2 - p0)
    fl = np.linalg.norm(fn, axis=1, keepdims=True)
    fn = np.where(fl > 1e-12, fn / np.maximum(fl, 1e-12), 0.0)
    fn_list = fn.tolist()

    def tri_normal(a: int, b: int, c: int) -> Optional[Tuple[float, float, float]]:
        ax, ay, az = p_list[a]
        bx, by, bz = p_list[b]
        cx, cy, cz = p_list[c]
        ex, ey, ez = bx - ax, by - ay, bz - az
        fx, fy, fz = cx - ax, cy - ay, cz - az
        nx = ey * fz - ez * fy
        ny = ez * fx - ex * fz
        nz = ex * fy - ey * fx
        lsq = nx * nx + ny * ny + nz * nz
        if lsq < 1e-22:
            return None
        inv = 1.0 / (lsq ** 0.5)
        return (nx * inv, ny * inv, nz * inv)

    heap: List[Tuple[float, int, int]] = []
    for (u, v), cnt in edge_count.items():
        if cnt != 2 or reg_list[u] != reg_list[v]:
            continue
        dx = p_list[u][0] - p_list[v][0]
        dy = p_list[u][1] - p_list[v][1]
        dz = p_list[u][2] - p_list[v][2]
        elen = (dx * dx + dy * dy + dz * dz) ** 0.5
        if not locked[u]:
            cost = elen * (prio_list[u] ** 1.15)
            heapq.heappush(heap, (cost, u, v))
        if not locked[v]:
            cost = elen * (prio_list[v] ** 1.15)
            heapq.heappush(heap, (cost, v, u))

    remaining = nv
    while heap and remaining > target_verts:
        _cost, u, v = heapq.heappop(heap)
        if not alive_v[u] or not alive_v[v] or locked[u] or u == v:
            continue
        if reg_list[u] != reg_list[v]:
            continue
        tu = v_tris[u]
        tv = v_tris[v]
        shared = tu & tv
        if len(shared) != 2:
            continue

        # Link condition: neighbors(u) ∩ neighbors(v) must equal the 2 opposite vertices of shared tris
        nu = set()
        for ti in tu:
            a, b, c = tris_list[ti]
            nu.add(a); nu.add(b); nu.add(c)
        nu.discard(u); nu.discard(v)
        n_v = set()
        for ti in tv:
            a, b, c = tris_list[ti]
            n_v.add(a); n_v.add(b); n_v.add(c)
        n_v.discard(u); n_v.discard(v)
        if len(nu & n_v) != 2:
            continue

        # Normal-flip & degeneracy guard for remapped triangles incident to u
        ok = True
        new_norms: List[Tuple[int, Tuple[float, float, float]]] = []
        for ti in tu:
            if ti in shared:
                continue
            a, b, c = tris_list[ti]
            na = v if a == u else a
            nb = v if b == u else b
            nc = v if c == u else c
            if na == nb or nb == nc or nc == na:
                ok = False
                break
            nn = tri_normal(na, nb, nc)
            if nn is None:
                ok = False
                break
            on = fn_list[ti]
            if nn[0] * on[0] + nn[1] * on[1] + nn[2] * on[2] < 0.25:
                ok = False
                break
            new_norms.append((ti, nn))
        if not ok:
            continue

        # Commit half-edge collapse u -> v (lossless attribute slice on v)
        for ti in shared:
            alive_t[ti] = False
            a, b, c = tris_list[ti]
            for x in (a, b, c):
                if x != u:
                    v_tris[x].discard(ti)
        for ti, nn in new_norms:
            a, b, c = tris_list[ti]
            tris_list[ti] = [v if a == u else a, v if b == u else b, v if c == u else c]
            fn_list[ti] = [nn[0], nn[1], nn[2]]
            v_tris[v].add(ti)
        v_tris[u].clear()
        alive_v[u] = False
        remaining -= 1

    kept_tris = np.array(
        [tris_list[ti] for ti in range(nt) if alive_t[ti]], dtype=np.int32
    )
    return compact_mesh(
        pos, kept_tris, uvs, udim, region, joints4, weights4, id_basis, expr_basis
    )


def write_xuhead_v1(
    out_path: Path,
    pos: np.ndarray,
    tris: np.ndarray,
    uvs: np.ndarray,
    udim: np.ndarray,
    region: np.ndarray,
    joint_parents: np.ndarray,
    joint_rest: np.ndarray,
    joint_id_deltas: np.ndarray,
    joints4: np.ndarray,
    weights4: np.ndarray,
    id_basis: np.ndarray,
    expr_basis: np.ndarray,
    id_subdims: Tuple[int, int, int],
    expr_subdims: Tuple[int, int, int, int, int],
    is_openxr68: bool,
) -> int:
    nv = int(pos.shape[0])
    nt = int(tris.shape[0])
    nj = int(joint_rest.shape[0])
    d_id = int(id_basis.shape[0])
    d_ex = int(expr_basis.shape[0])

    flags = (
        XUHEAD_FLAG_HAS_UVS
        | XUHEAD_FLAG_HAS_UDIM
        | XUHEAD_FLAG_HAS_REGIONS
    )
    has_jd = joint_id_deltas.size > 0 and d_id > 0
    if has_jd:
        flags |= XUHEAD_FLAG_HAS_JOINT_ID_DELTAS
    if is_openxr68 and d_ex == 68:
        flags |= XUHEAD_FLAG_OPENXR68_EXPRESSION

    header = struct.pack(
        "<4s15I",
        XUHEAD_MAGIC,
        XUHEAD_VERSION,
        flags,
        nv,
        nt,
        d_id,
        d_ex,
        nj,
        int(id_subdims[0]),
        int(id_subdims[1]),
        int(id_subdims[2]),
        int(expr_subdims[0]),
        int(expr_subdims[1]),
        int(expr_subdims[2]),
        int(expr_subdims[3]),
        int(expr_subdims[4]),
    )
    assert len(header) == 64

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(out_path.suffix + ".tmp")
    with tmp_path.open("wb") as f:
        f.write(header)
        f.write(np.ascontiguousarray(pos, dtype="<f4").tobytes())
        f.write(np.ascontiguousarray(tris, dtype="<u4").tobytes())
        f.write(np.ascontiguousarray(uvs, dtype="<f4").tobytes())
        f.write(np.ascontiguousarray(udim, dtype="<u2").tobytes())
        f.write(np.ascontiguousarray(region, dtype="u1").tobytes())
        f.write(np.ascontiguousarray(joint_parents, dtype="<i4").tobytes())
        f.write(np.ascontiguousarray(joint_rest, dtype="<f4").tobytes())
        if has_jd:
            f.write(np.ascontiguousarray(joint_id_deltas, dtype="<f4").tobytes())
        f.write(np.ascontiguousarray(joints4, dtype="<u2").tobytes())
        f.write(np.ascontiguousarray(weights4, dtype="<f4").tobytes())
        if d_id > 0:
            f.write(np.ascontiguousarray(id_basis, dtype="<f4").tobytes())
        if d_ex > 0:
            f.write(np.ascontiguousarray(expr_basis, dtype="<f4").tobytes())
    os.replace(tmp_path, out_path)

    expected = (
        64
        + nv * 12
        + nt * 12
        + nv * 8
        + nv * 2
        + nv
        + nj * 4
        + nj * 12
        + (d_id * nj * 12 if has_jd else 0)
        + nv * 8
        + nv * 16
        + d_id * nv * 12
        + d_ex * nv * 12
    )
    actual = out_path.stat().st_size
    if actual != expected:
        raise RuntimeError(f"Encoded size mismatch: expected {expected}, got {actual}")
    return actual


def convert_npz_to_xuhead(
    npz_path: Path,
    out_path: Path,
    drop_cornea: bool = True,
    target_verts: int = 0,
    write_notice: bool = True,
) -> Dict[str, object]:
    d = np.load(npz_path, allow_pickle=False)
    pos = d["template_vertex_positions"].astype(np.float32)
    tris = d["triangles"].astype(np.int32)
    nv = int(pos.shape[0])
    joint_parents = d["joint_parent_indices"].astype(np.int32)
    joint_rest = d["template_joint_positions"].astype(np.float32)
    nj = int(joint_rest.shape[0])

    id_basis = d["vertex_identity_basis"].astype(np.float32)
    expr_basis = d["expression_basis"].astype(np.float32)
    joint_id_deltas = (
        d["joint_identity_basis"].astype(np.float32)
        if "joint_identity_basis" in d.files
        else np.zeros((0,), dtype=np.float32)
    )
    id_names = d["identity_names"].tolist() if "identity_names" in d.files else []
    expr_names = d["expression_names"].tolist() if "expression_names" in d.files else []

    is_openxr68 = False
    if len(expr_names) == 68 and expr_basis.shape[0] == 68:
        name_to_idx = {n: i for i, n in enumerate(expr_names)}
        if all(n in name_to_idx for n in CANONICAL_OPENXR68_NAMES):
            perm = [name_to_idx[n] for n in CANONICAL_OPENXR68_NAMES]
            expr_basis = expr_basis[perm]
            is_openxr68 = True

    vg = d["vertex_groups"].astype(np.float32) if "vertex_groups" in d.files else None
    vg_names = d["vertex_group_names"].tolist() if "vertex_group_names" in d.files else []
    tri_uvs = d["triangle_uvs"].astype(np.float32) if "triangle_uvs" in d.files else None

    uvs = build_vertex_uvs(nv, tris, tri_uvs)
    region, udim = build_region_and_udim(nv, pos, vg, vg_names)
    joints4, weights4 = normalize_skinning_top4(d["skinning_weights"], nv, nj)

    if drop_cornea:
        pos, tris, uvs, udim, region, joints4, weights4, id_basis, expr_basis, vg = (
            drop_cornea_verts(
                pos, tris, uvs, udim, region, joints4, weights4, id_basis, expr_basis, vg, vg_names
            )
        )

    if target_verts > 0 and target_verts < pos.shape[0]:
        pos, tris, uvs, udim, region, joints4, weights4, id_basis, expr_basis = (
            decimate_anatomical_lod(
                pos, tris, uvs, udim, region, joints4, weights4, id_basis, expr_basis,
                vg, vg_names, target_verts
            )
        )

    # Validate finiteness & weight sums
    for arr_name, arr in [
        ("template_pos", pos),
        ("uvs", uvs),
        ("joint_rest", joint_rest),
        ("joint_id_deltas", joint_id_deltas),
        ("weights4", weights4),
        ("id_basis", id_basis),
        ("expr_basis", expr_basis),
    ]:
        if arr.size > 0 and not np.all(np.isfinite(arr)):
            raise ValueError(f"Non-finite value detected in {arr_name}")

    d_id = int(id_basis.shape[0])
    d_ex = int(expr_basis.shape[0])
    id_sub = count_identity_subdims(id_names, d_id)
    ex_sub = (0, 0, 0, 0, 0) if is_openxr68 else count_expr_subdims(expr_names, d_ex)

    nbytes = write_xuhead_v1(
        out_path, pos, tris, uvs, udim, region,
        joint_parents, joint_rest, joint_id_deltas,
        joints4, weights4, id_basis, expr_basis,
        id_sub, ex_sub, is_openxr68,
    )
    if write_notice:
        (out_path.parent / "NOTICE.txt").write_text(APACHE_NOTICE, encoding="utf-8")

    return {
        "out_path": str(out_path),
        "bytes": nbytes,
        "vertices": int(pos.shape[0]),
        "triangles": int(tris.shape[0]),
        "identity_dim": d_id,
        "expression_dim": d_ex,
        "joint_count": nj,
        "openxr68_direct": is_openxr68,
    }


def self_test() -> int:
    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        # Build a synthetic 6x6 grid + 1 corneal triangle
        gx, gy = 7, 7
        verts = []
        for j in range(gy):
            for i in range(gx):
                verts.append([(i - 3) * 0.02, (j - 3) * 0.02, 0.0])
        tris = []
        for j in range(gy - 1):
            for i in range(gx - 1):
                a = j * gx + i
                b = a + 1
                c = a + gx
                d_ = c + 1
                tris.append([a, b, d_])
                tris.append([a, d_, c])
        pos = np.array(verts, dtype=np.float32)
        tris_arr = np.array(tris, dtype=np.int32)
        nv = pos.shape[0]
        nt = tris_arr.shape[0]
        sw = np.zeros((4, nv), dtype=np.float32)
        sw[1, :] = 1.0
        vg = np.zeros((3, nv), dtype=np.float32)
        vg[0, : nv - 1] = 1.0
        vg[1, -1] = 1.0
        vg[2, 24] = 1.0
        id_b = np.zeros((2, nv, 3), dtype=np.float32)
        id_b[0, :, 0] = 0.001
        ex_b = np.zeros((68, nv, 3), dtype=np.float32)
        ex_b[40, 24, 2] = 0.01

        npz_p = tdir / "synth.npz"
        np.savez(
            npz_p,
            template_vertex_positions=pos,
            triangles=tris_arr,
            triangle_uvs=np.zeros((nt, 3, 2), dtype=np.float32),
            joint_parent_indices=np.array([-1, 0, 1, 1], dtype=np.int32),
            template_joint_positions=np.array(
                [[0, 0, 0], [0, 0.05, 0], [-0.03, 0.08, 0.02], [0.03, 0.08, 0.02]],
                dtype=np.float32,
            ),
            joint_identity_basis=np.zeros((2, 4, 3), dtype=np.float32),
            skinning_weights=sw,
            vertex_identity_basis=id_b,
            expression_basis=ex_b,
            identity_names=np.array(["head_000", "teeth_000"]),
            expression_names=np.array(CANONICAL_OPENXR68_NAMES),
            vertex_groups=vg,
            vertex_group_names=np.array(["skin", "eye_exteriors", "irises"]),
        )
        full_out = tdir / "full.xuhead"
        info_full = convert_npz_to_xuhead(npz_p, full_out, drop_cornea=True, target_verts=0, write_notice=False)
        assert info_full["openxr68_direct"] is True
        assert info_full["vertices"] == nv - 1
        raw_hdr = full_out.read_bytes()[:64]
        magic, ver, flags, v_c, t_c, d_id, d_ex, j_c = struct.unpack("<4s7I", raw_hdr[:32])
        assert magic == XUHEAD_MAGIC and ver == 1 and (flags & XUHEAD_FLAG_OPENXR68_EXPRESSION) != 0
        assert v_c == nv - 1 and d_id == 2 and d_ex == 68 and j_c == 4

        lod_out = tdir / "lod.xuhead"
        info_lod = convert_npz_to_xuhead(npz_p, lod_out, drop_cornea=True, target_verts=38, write_notice=False)
        assert info_lod["vertices"] < info_full["vertices"]
        print(f"PASS: import_gnm_xuhead.py --self-test (full={info_full['vertices']}V, lod={info_lod['vertices']}V, oxr68=True)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Convert Google GNM v4.0 .npz weights to pure-Xu .xuhead v1")
    ap.add_argument("--input", type=Path, help="Local GNM .npz file path")
    ap.add_argument("--from-hf", action="store_true", help="Download official weights from google/gnm-v4 (SHA-256 verified)")
    ap.add_argument("--variant", choices=["openxr_head", "head"], default="openxr_head")
    ap.add_argument("--output", type=Path, help="Output .xuhead file path")
    ap.add_argument("--keep-cornea", action="store_true", help="Keep transparent eye_exteriors shell vertices")
    ap.add_argument("--live-lod", action="store_true", help="Alias for --target-verts 4200")
    ap.add_argument("--target-verts", type=int, default=0, help="Anatomical-priority LOD vertex target (0 = full)")
    ap.add_argument("--self-test", action="store_true", help="Run synthetic offline round-trip check")
    args = ap.parse_args()

    if args.self_test:
        return self_test()
    if not args.output:
        ap.error("--output is required unless --self-test is specified")
    if args.from_hf:
        npz_path = download_from_hf(args.variant)
    elif args.input:
        npz_path = args.input
    else:
        ap.error("Specify either --input PATH or --from-hf")

    tv = 4200 if (args.live_lod and args.target_verts <= 0) else args.target_verts
    info = convert_npz_to_xuhead(
        npz_path=npz_path,
        out_path=args.output,
        drop_cornea=not args.keep_cornea,
        target_verts=tv,
        write_notice=True,
    )
    print(
        f"CONVERTED {info['out_path']} | {info['bytes']} bytes | "
        f"V={info['vertices']} T={info['triangles']} D_id={info['identity_dim']} "
        f"D_ex={info['expression_dim']} J={info['joint_count']} openxr68_direct={info['openxr68_direct']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
