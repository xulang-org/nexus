#!/usr/bin/env python3
"""End-to-end stdio JSON-RPC 2.0 verification for Nexus Engine's `nexus-mcp` server."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def make_scene_json() -> str:
    return json.dumps({
        "format": "xu.scene",
        "version": 1,
        "nodes": [
            {
                "name": "World",
                "type": "Node3D",
                "parent": -1,
                "visible": True,
                "process": "inherit",
                "transform": [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1],
            },
            {
                "name": "Hero",
                "type": "Node3D",
                "parent": 0,
                "visible": True,
                "process": "inherit",
                "transform": [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 1, 0, 2, 1],
            },
        ],
        "resources": [],
        "surfaces": [],
        "audio_buses": [],
        "audio_emitters": [],
        "scripts": [],
        "script_connections": [],
        "lights": [],
    })


def send_rpc(proc: subprocess.Popen[str], payload: dict) -> dict:
    assert proc.stdin is not None and proc.stdout is not None
    proc.stdin.write(json.dumps(payload) + "\n")
    proc.stdin.flush()
    line = proc.stdout.readline()
    assert line, f"EOF waiting for response to {payload.get('method')}"
    return json.loads(line)


def call_tool(proc: subprocess.Popen[str], req_id: int, name: str, arguments: dict) -> tuple[bool, dict]:
    resp = send_rpc(proc, {
        "jsonrpc": "2.0",
        "id": req_id,
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    })
    assert "result" in resp, f"tool {name} returned error: {resp}"
    res = resp["result"]
    is_err = bool(res.get("isError", False))
    text = res["content"][0]["text"]
    return is_err, (json.loads(text) if not is_err and text.startswith("{") else {"raw": text})


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bin", default="build/nexus-mcp", help="Path to nexus-mcp binary")
    args = parser.parse_args()
    bin_path = Path(args.bin)
    if not bin_path.is_file():
        print(f"ERROR: missing binary {bin_path}", file=sys.stderr)
        return 1

    # Self-test mode
    st = subprocess.run([str(bin_path), "--self-test"], capture_output=True, text=True, check=True)
    assert "PASS: nexus-mcp self-test" in st.stdout, st.stdout

    with tempfile.TemporaryDirectory(prefix="nexus-mcp-test-") as td:
        scene_path = Path(td) / "world.xuscene"
        scene_path.write_text(make_scene_json(), encoding="utf-8")
        base_human = Path(td) / "base.xuhuman"
        cand_human = Path(td) / "cand.xuhuman"
        triptych_png = Path(td) / "triptych.png"
        meas_csv = Path(td) / "meas.csv"
        export_dir = Path(td) / "bundle_out"

        proc = subprocess.Popen(
            [str(bin_path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            init = send_rpc(proc, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
            assert init["result"]["serverInfo"]["name"] == "nexus-mcp", init
            assert init["result"]["protocolVersion"] == "2024-11-05", init

            tools_resp = send_rpc(proc, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
            tool_names = {t["name"] for t in tools_resp["result"]["tools"]}
            for required in (
                "project.info", "critic.check", "scene.inspect", "scene.patch",
                "material.write", "material.compare", "critic.play", "xacp.call",
                "controls.list", "controls.set", "viewport.capture_triptych",
                "character.measurements", "fitting.critic", "character.studio",
                "solid.spec", "solid.eval", "solid.audit", "character.attach_prop",
                "scene.render", "xuhead.studio", "material.parity", "script.inspect",
            ):
                assert required in tool_names, f"missing MCP tool: {required}"
            assert len(tool_names) == 22, tool_names

            res_list = send_rpc(proc, {"jsonrpc": "2.0", "id": 3, "method": "resources/list"})
            uris = {r["uri"] for r in res_list["result"]["resources"]}
            assert "nexus://recipes/index" in uris, uris
            assert "nexus://recipes/character-studio" in uris, uris
            assert "nexus://recipes/solid-pipe" in uris, uris
            assert len(uris) == 6, uris

            res_read = send_rpc(proc, {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "resources/read",
                "params": {"uri": "nexus://recipes/character-studio"},
            })
            assert "viewport.capture_triptych" in res_read["result"]["contents"][0]["text"], res_read

            err, insp = call_tool(proc, 5, "scene.inspect", {"scene_path": str(scene_path)})
            assert not err and insp["node_count"] == 2, insp

            err, patch = call_tool(proc, 6, "scene.patch", {
                "scene_path": str(scene_path),
                "dry_run": False,
                "run_critic": True,
                "ops": [
                    {"op": "add_node", "parent": "World", "name": "Lamp", "kind": "Node3D", "position": [0, 3, 0]},
                    {"op": "set_material_override", "node": "Lamp", "slot": 0, "name": "BrightLamp", "base_color": [0.99, 0.99, 0.99], "roughness": 0.05},
                ],
            })
            assert not err and patch["patch"]["node_count"] == 3, patch
            assert patch["critic"]["warning_count"] >= 2, patch

            err, crep = call_tool(proc, 7, "critic.check", {"scene_path": str(scene_path), "strict": False})
            assert not err and crep["passed"] is True, crep

            err, mc = call_tool(proc, 8, "material.compare", {
                "base_color": [0.2, 0.18, 0.15],
                "roughness": 0.5,
                "ref_luma": 0.65,
            })
            assert not err and len(mc["rigs"]) == 3 and len(mc["advices"]) >= 1, mc

            err, mp = call_tool(proc, 80, "material.parity", {"suite": True, "try_gpu": False})
            assert not err and mp["passed"] is True and mp["metallic_tint_ok"] is True, mp

            xubc_path = Path(td) / "probe.xubc"
            xubc_payload = json.dumps({
                "format": 1,
                "api": 1,
                "profile": "xu-scalar-v1",
                "module": "mcp_probe",
                "class": "McpProbe",
                "source_hash": "0" * 64,
                "fields": [{"id": 1, "name": "acc", "default": 0.0}],
                "signals": [],
                "functions": [{"id": 0, "name": "tick", "kind": 1, "entry": 0, "end": 4}],
                "registers": [1, 1, 1, 1],
                "constants": [],
                "code": [
                    [4, 2, 0, 0, 5, 4],
                    [6, 3, 2, 0, 5, 10],
                    [5, 0, 3, 0, 5, 4],
                    [20, 0, 3, 0, 6, 4],
                ],
            })
            xubc_path.write_text("XUSCRIPT-1\n" + xubc_payload, encoding="utf-8")
            err, si = call_tool(proc, 81, "script.inspect", {
                "xubc_path": str(xubc_path),
                "disassemble": True,
                "run_tick": True,
                "delta": 0.25,
                "watch_field": "acc",
            })
            assert not err and si["module"] == "mcp_probe" and len(si["disassembly"]) == 4, si
            assert si["pause_event"]["watch_field"] == "acc" and abs(si["pause_event"]["new_value"] - 0.25) < 1e-6, si

            err, play = call_tool(proc, 9, "critic.play", {
                "scenario": {
                    "name": "McpReachTest",
                    "seed": 11,
                    "max_frames": 300,
                    "start": [0, 0, 0],
                    "bounds_min": [-6, -1, -6],
                    "bounds_max": [6, 4, 6],
                    "goals": [{"name": "Target", "position": [3, 0, -2], "radius": 1.0}],
                    "verify_determinism": True,
                }
            })
            assert not err and play["passed"] is True and play["determinism_verified"] is True, play

            # Digital Human & Garment Studio closed-loop MCP verification
            err, init_base = call_tool(proc, 10, "character.studio", {
                "action": "init",
                "xuhuman_path": str(base_human),
                "name": "McpHero",
                "with_garment": True,
                "with_hair": True,
            })
            assert not err and init_base["initialized"] is True and init_base["has_garment"] is True, init_base
            cand_human.write_text(base_human.read_text(encoding="utf-8"), encoding="utf-8")

            err, clist = call_tool(proc, 11, "controls.list", {
                "xuhuman_path": str(cand_human),
                "group": "body",
            })
            assert not err and clist["returned"] >= 4, clist

            # Stale CAS expected value must reject entire batch atomically
            err, cas_bad = call_tool(proc, 12, "controls.set", {
                "xuhuman_path": str(cand_human),
                "mutations": [
                    {"id": "style.is_anime", "value": 1.0, "expected": 0.0},
                    {"id": "body.height_cm", "value": 175.0, "expected": 190.0},
                ],
            })
            assert not err and cas_bad["applied"] is False and cas_bad["failures"][0]["code"] == "CAS_CONFLICT", cas_bad

            # Query style controls first, then mutate shading/warmth with exact CAS expected values
            err, style_list = call_tool(proc, 13, "controls.list", {
                "xuhuman_path": str(cand_human),
                "group": "style",
            })
            assert not err and style_list["returned"] >= 10, style_list
            style_vals = {c["id"]: c["value"] for c in style_list["controls"]}

            err, cas_ok = call_tool(proc, 14, "controls.set", {
                "xuhuman_path": str(cand_human),
                "mutations": [
                    {"id": "style.warmth", "value": 52.0, "expected": style_vals["style.warmth"]},
                    {"id": "style.bands", "value": 4.0, "expected": style_vals["style.bands"]},
                ],
            })
            assert not err and cas_ok["applied"] is True and cas_ok["updated_count"] == 2, cas_ok

            err, fit_pass = call_tool(proc, 15, "fitting.critic", {
                "baseline_xuhuman_path": str(base_human),
                "candidate_xuhuman_path": str(cand_human),
                "panel_size": 96,
            })
            assert not err and fit_pass["passed"] is True and fit_pass["camera_keys_matched"] is True and fit_pass["sole_grounded"] is True, fit_pass

            # Toggle Anime Stylized mode (activates Anime hair lock clustering) -> verify triptych & regression sensitivity
            err, cas_anime = call_tool(proc, 16, "controls.set", {
                "xuhuman_path": str(cand_human),
                "mutations": [
                    {"id": "style.is_anime", "value": 1.0, "expected": style_vals["style.is_anime"]},
                    {"id": "style.ink", "value": 85.0, "expected": style_vals["style.ink"]},
                ],
            })
            assert not err and cas_anime["applied"] is True and cas_anime["updated_count"] == 2, cas_anime

            err, trip = call_tool(proc, 17, "viewport.capture_triptych", {
                "xuhuman_path": str(cand_human),
                "region": "full",
                "panel_size": 96,
                "out_png_path": str(triptych_png),
            })
            assert not err and trip["width"] == 288 and trip["height"] == 96 and len(trip["camera_key"]) == 64 and trip["is_anime"] is True, trip
            assert triptych_png.is_file() and triptych_png.stat().st_size > 200

            err, meas = call_tool(proc, 18, "character.measurements", {
                "xuhuman_path": str(cand_human),
                "csv_out_path": str(meas_csv),
            })
            assert not err and meas["sole_ground_gap_mm"] <= 0.5 and len(meas["measurements"]) == 25, meas
            assert meas_csv.is_file() and "waist_circumference" in meas_csv.read_text(encoding="utf-8")

            err, fit_reg = call_tool(proc, 19, "fitting.critic", {
                "baseline_xuhuman_path": str(base_human),
                "candidate_xuhuman_path": str(cand_human),
                "panel_size": 96,
            })
            assert not err and fit_reg["passed"] is False and fit_reg["camera_keys_matched"] is True and fit_reg["worst_iou_drop_pp"] > 0.2, fit_reg

            err, exp_res = call_tool(proc, 20, "character.studio", {
                "action": "export",
                "xuhuman_path": str(cand_human),
                "out_dir": str(export_dir),
                "panel_size": 96,
            })
            assert not err and exp_res["joint_count"] == 127 and Path(exp_res["posed_glb_path"]).is_file(), exp_res

            # Hard-Surface Agent-CAD (.xupipe), 2-manifold audit, AgX path-trace & 127-joint prop attachment
            res_pipe_recipe = send_rpc(proc, {
                "jsonrpc": "2.0",
                "id": 21,
                "method": "resources/read",
                "params": {"uri": "nexus://recipes/solid-pipe"},
            })
            assert "solid.eval" in res_pipe_recipe["result"]["contents"][0]["text"], res_pipe_recipe

            err, spec_res = call_tool(proc, 22, "solid.spec", {})
            assert not err and "bevel" in spec_res["raw"] and "subsurf" in spec_res["raw"], spec_res

            solid_glb = Path(td) / "visor_scene.glb"
            solid_stl = Path(td) / "visor_scene.stl"
            solid_png = Path(td) / "visor_scene.png"
            visor_script = (
                'frame = box(0.28, 0.10, 0.16) | bevel("vertical", 0.025, segs=2) | cut(cyl(0.04, 0.24, segs=16)) | mat("steel")\n'
                'lens = sphere(0.038, segs=16, rings=8) | mat("glass")\n'
                'render(width=40, height=30, spp=2, bounces=2, tonemap="agx", denoise=true)\n'
            )
            err, seval = call_tool(proc, 23, "solid.eval", {
                "script": visor_script,
                "time_t": 0.0,
                "out_glb_path": str(solid_glb),
                "out_stl_path": str(solid_stl),
                "out_png_path": str(solid_png),
            })
            assert not err and seval["part_count"] == 2 and seval["all_watertight"] is True and seval["all_manifold"] is True, seval
            assert solid_glb.is_file() and solid_stl.is_file() and solid_png.is_file(), seval

            err, saud_glb = call_tool(proc, 24, "solid.audit", {"path": str(solid_glb)})
            assert not err and saud_glb["watertight"] is True and saud_glb["manifold"] is True and saud_glb["boundary_edges"] == 0, saud_glb

            err, saud_stl = call_tool(proc, 25, "solid.audit", {"path": str(solid_stl)})
            assert not err and saud_stl["watertight"] is True and saud_stl["manifold"] is True and saud_stl["boundary_edges"] == 0, saud_stl

            attached_glb = Path(td) / "hero_with_visor.glb"
            err, att_res = call_tool(proc, 26, "character.attach_prop", {
                "xuhuman_path": str(cand_human),
                "script": visor_script,
                "joint": "head",
                "offset": [0.0, 0.04, 0.11],
                "scale": 0.5,
                "out_glb_path": str(attached_glb),
            })
            assert not err and att_res["joint_index"] == 113 and att_res["prop_watertight"] is True and attached_glb.is_file(), att_res

            # Spawn .xupipe assembly directly into .xuscene, inspect 2-manifold solids, and render AgX path-traced scene PNG
            err, sp_patch = call_tool(proc, 27, "scene.patch", {
                "scene_path": str(scene_path),
                "dry_run": False,
                "run_critic": True,
                "ops": [
                    {
                        "op": "spawn_solid_pipe",
                        "parent": "World",
                        "name": "VisorMount",
                        "position": [0.0, 0.6, 0.0],
                        "script": visor_script,
                    }
                ],
            })
            assert not err and sp_patch["critic"]["passed"] is True, sp_patch

            err, sp_insp = call_tool(proc, 28, "scene.inspect", {"scene_path": str(scene_path)})
            assert not err and sp_insp["editable_mesh_count"] == 2 and len(sp_insp["solids"]) == 2, sp_insp
            assert all(s["watertight"] and s["manifold"] for s in sp_insp["solids"]), sp_insp

            scene_render_png = Path(td) / "world_agx_pt.png"
            err, sren = call_tool(proc, 29, "scene.render", {
                "scene_path": str(scene_path),
                "out_png_path": str(scene_render_png),
                "mode": "pathtrace",
                "tonemap": "agx",
                "width": 48,
                "height": 36,
                "spp": 2,
                "bounces": 2,
                "denoise": True,
            })
            assert not err and sren["instance_count"] == 2 and sren["bvh_nodes"] > 0 and scene_render_png.is_file(), sren

            err, xh_insp = call_tool(proc, 30, "xuhead.studio", {"action": "inspect", "xuhead_path": "native"})
            assert not err and xh_insp["version"] == 1 and xh_insp["vertex_count"] > 0 and xh_insp["joint_count"] == 4, xh_insp

            oxr_w = [0.0] * 68
            oxr_w[12] = 0.9
            oxr_w[24] = 0.65
            err, xh_map = call_tool(proc, 31, "xuhead.studio", {"action": "map_openxr_arkit", "openxr_weights": oxr_w})
            assert not err and xh_map["count"] == 52 and abs(xh_map["arkit_weights"][8] - 0.9) < 1e-5 and abs(xh_map["arkit_weights"][24] - 0.65) < 1e-5, xh_map

            xh_out = Path(td) / "xuhead_export"
            err, xh_exp = call_tool(proc, 32, "xuhead.studio", {
                "action": "export",
                "xuhead_path": "native",
                "out_dir": str(xh_out),
                "panel_size": 256,
            })
            assert not err and xh_exp["foreground_pixels"] > 100 and (xh_out / "xuhead.glb").is_file() and (xh_out / "portrait.png").is_file(), xh_exp

            studio_xh = Path(td) / "studio.xuhead"
            err, xh_bld = call_tool(proc, 33, "xuhead.studio", {
                "action": "build_studio",
                "out_xuhead_path": str(studio_xh),
            })
            assert not err and studio_xh.is_file() and xh_bld["vertex_count"] > 1000 and xh_bld["triangle_count"] > 2000, xh_bld

            studio_png = Path(td) / "studio_frame.png"
            err, xh_rf = call_tool(proc, 34, "xuhead.studio", {
                "action": "render_frame",
                "xuhead_path": str(studio_xh),
                "out_png_path": str(studio_png),
                "panel_size": 256,
                "head_yaw_deg": 14.0,
                "openxr_weights": oxr_w,
            })
            assert not err and studio_png.is_file() and xh_rf["foreground_pixels"] > 4000, xh_rf

            assert proc.stdin is not None
            proc.stdin.close()
            proc.wait(timeout=10)
            assert proc.returncode == 0, f"nexus-mcp exited with {proc.returncode}"
        finally:
            if proc.poll() is None:
                proc.terminate()

    print("PASS: nexus-mcp JSON-RPC 2.0 end-to-end checks (initialize, 22 tools, 6 recipes, CAS, triptych, measurements, fitting.critic, solid.eval/audit, character.attach_prop, scene.render, xuhead.studio, material.parity, script.inspect)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
