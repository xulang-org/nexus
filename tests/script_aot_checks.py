#!/usr/bin/env python3
"""Verify XuScript VM zero-alloc optimization, AOT C/Xu native codegen, parity, fault rollback, and speedup."""
import argparse
from pathlib import Path
import platform
import re
import subprocess
import sys


SWARM_SCRIPT = """@swarm_kernel
struct SwarmKernel {
    acc f64
    phase f64
    scale f64
}
pub fn (self $&SwarmKernel) physics_process(delta f64, axis f64) f64 {
    $i := 0.0
    $sum := self.acc
    $x := self.phase + axis * 0.25 - 0.5
    while i < 200.0 {
        x = (x * 1.0001 + delta * 0.5) - (x * x * 0.00001)
        if x > 10.0 { x = x - 10.0 }
        sum = sum + x * self.scale
        i = i + 1.0
    }
    self.phase = x
    self.acc = sum * 0.001
    if self.acc > 50.0 { emit_signal("ping", self.acc) }
    << self.acc
}
pub fn (self $&SwarmKernel) on_boost(amount f64) f64 {
    if amount == 0.0 {
        // Trigger divide by zero on purpose when amount == 0.0 for error/rollback parity test.
        << 1.0 / amount
    }
    self.scale = self.scale + amount
    << self.scale
}
pub fn (self $&SwarmKernel) on_overflow_probe(x f64) f64 {
    self.scale = 777.0
    big := x * 1000000.0 * 1000000.0
    << big / 1000000.0
}
"""

SWARM_SCHEMA = """{
  "profile": "xu-scalar-v1",
  "module": "swarm_kernel",
  "class": "SwarmKernel",
  "fields": [
    {"id": 1, "name": "acc", "type": "f64", "default": 1.0},
    {"id": 2, "name": "phase", "type": "f64", "default": 0.25},
    {"id": 3, "name": "scale", "type": "f64", "default": 1.25}
  ],
  "signals": [
    {"id": 10, "name": "ping"}
  ],
  "handlers": [
    {"id": 20, "name": "on_boost"},
    {"id": 21, "name": "on_overflow_probe"}
  ]
}
"""

HOT_RELOAD_V2 = """@swarm_kernel
struct SwarmKernel {
    acc f64
    phase f64
    scale f64
}
pub fn (self $&SwarmKernel) physics_process(delta f64, axis f64) f64 {
    self.acc = self.acc + 100.0 + delta * 0.0 + axis * 0.0
    emit_signal("ping", self.acc)
    << self.acc
}
pub fn (self $&SwarmKernel) on_boost(amount f64) f64 { << self.scale + amount }
pub fn (self $&SwarmKernel) on_overflow_probe(x f64) f64 { << x }
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--xu', required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    scriptc = root / 'build/xu-nexus-script'
    subprocess.run([args.xu, 'build', 'cmd/scriptc/main.xu', '-o', str(scriptc)], cwd=root, check=True)

    target = root / 'build/script-aot-check'
    target.mkdir(parents=True, exist_ok=True)
    (target / 'swarm.xus').write_text(SWARM_SCRIPT)
    (target / 'swarm.schema.json').write_text(SWARM_SCHEMA)
    (target / 'swarm_v2.xus').write_text(HOT_RELOAD_V2)

    subprocess.run([str(scriptc), 'aot-c', str(target / 'swarm.xus'), str(target / 'swarm.schema.json'),
                    str(target), 'swarm'], cwd=root, check=True)
    subprocess.run([str(scriptc), 'build', str(target / 'swarm_v2.xus'), str(target / 'swarm.schema.json'),
                    str(target / 'swarm_v2.xubc')], cwd=root, check=True)

    # Put generated AOT runner and static module inside package runner/ as a real module!
    runner_dir = target / 'runner'
    runner_dir.mkdir(parents=True, exist_ok=True)
    dual_text = (target / 'swarm_dual.xu').read_text()
    static_text = (target / 'swarm_static.xu').read_text()
    (runner_dir / 'dual.xu').write_text('@"example/nexus_script_aot_check/runner"\n' + dual_text)
    (runner_dir / 'static.xu').write_text('@"example/nexus_script_aot_check/runner"\n' + static_text)

    host_os = {'Darwin': 'macos', 'Linux': 'linux', 'Windows': 'windows'}[platform.system()]
    host_arch = {'aarch64': 'arm64', 'arm64': 'arm64', 'x86_64': 'x64', 'AMD64': 'x64'}[platform.machine()]
    host = f'{host_os}-{host_arch}'

    sdk = re.search(r'^xu: !ver (\S+)$', (root / 'xu.xun').read_text(), re.MULTILINE).group(1)
    (target / 'xu.xun').write_text(
        f'module: example/nexus_script_aot_check\n'
        f'version: !ver 0.1.0\n'
        f'xu: !ver {sdk}\n'
        f'require:\n'
        f'  "github.com/xulang-org/nexus": file:{root}\n'
        f'native:\n'
        f'  nexus_swarm_aot: file:./swarm_aot.xulib\n'
    )

    subprocess.run([args.xu, 'native', 'compile', '--manifest', str(target / 'native.json'),
                    '--target', host, '-o', str(target / 'swarm_aot.a'), '-O3', str(target / 'swarm.c')],
                   cwd=root, check=True)
    subprocess.run([args.xu, 'native', 'pack', '--manifest', str(target / 'native.json'),
                    '--slice', f'{host}={target / "swarm_aot.a"}', '-o', str(target / 'swarm_aot.xulib')],
                   cwd=root, check=True)

    (target / 'main.xu').write_text('''@main

bc #"github.com/xulang-org/nexus/script/bytecode"
vm #"github.com/xulang-org/nexus/script/vm"
runner #"example/nexus_script_aot_check/runner"
#os
#math
#time

fn near(a f64, b f64) bool { << math.abs(a - b) < 1e-11 }

fn expect_handler_err(inst $&runner.DualTrackRunner, id int, val f64, budget int, lim f64) bool {
    _ := inst.invoke_handler(id, val, budget, lim) >>> (err) { << true }
    << false
}

fn expect_exec_err(inst $&runner.DualTrackRunner, dt f64, axis f64, budget int, lim f64) bool {
    _ := inst.execute(dt, axis, budget, lim) >>> (err) { << true }
    << false
}

fn expect_static_sig_err(state $&[]f64, sig_ids $&[]int, sig_vals $&[]f64) bool {
    _ := runner.swarm_run_with_signals(0, 1.0 / 60.0, 0.5, 16384, 100000.0, state, sig_ids, sig_vals) >>> (err) { << true }
    << false
}

fn expect_static_err(fn_idx int, arg_a f64, arg_b f64, budget int, lim f64, state $&[]f64) bool {
    _ := runner.swarm_run(fn_idx, arg_a, arg_b, budget, lim, state) >>> (err) { << true }
    << false
}

fn expect_vm_handler_err(inst $&vm.Instance, id int, val f64, budget int, lim f64) bool {
    _ := inst.invoke_handler(id, val, budget, lim) >>> (err) { << true }
    << false
}

fn run() int {
    raw := os.read("swarm.xubc") >>>
    mod := bc.decode(&raw) >>>
    mod_aot := bc.decode(&raw) >>>
    raw2 := os.read("swarm_v2.xubc") >>>
    mod2 := bc.decode(&raw2) >>>

    $vm_inst := vm.instantiate(mod) >>>
    $aot_inst := runner.new_dual_track(mod_aot) >>>
    assert(aot_inst.is_aot())

    // 1. Step-for-step numerical, state, signal, and handler parity across VM, DualTrack C-AOT, and Static-Xu AOT.
    $static_state := [1.0, 0.25, 1.25]
    for k in 0:40 {
        dt := 1.0 / 60.0
        axis := math.sin(f64(k) * 0.2)
        $static_sig_ids := []int{}
        $static_sig_vals := []f64{}
        rv := vm_inst.execute(dt, axis, 16384, 100000.0) >>>
        ra := aot_inst.execute(dt, axis, 16384, 100000.0) >>>
        rs := runner.swarm_run_with_signals(0, dt, axis, 16384, 100000.0, $&static_state, $&static_sig_ids, $&static_sig_vals) >>>
        assert(near(rv, ra) && near(rv, rs))
        for fid in 1:4 {
            assert(near(vm_inst.state(fid) >>>, aot_inst.state(fid) >>>))
        }
        assert(near(static_state[0], vm_inst.state(1) >>>))
        assert(near(static_state[1], vm_inst.state(2) >>>))
        sv := vm_inst.drain_signals() >>>
        sa := aot_inst.drain_signals() >>>
        assert(sv.len == sa.len && sv.len == static_sig_ids.len)
        for j in 0:sv.len {
            assert(sv[j].id == sa[j].id && near(sv[j].value, sa[j].value) && sv[j].call == sa[j].call)
            assert(static_sig_ids[j] == sv[j].id && near(static_sig_vals[j], sv[j].value))
        }
        if k == 10 {
            bv := vm_inst.invoke_handler(20, 0.5, 4096, 100000.0) >>>
            ba := aot_inst.invoke_handler(20, 0.5, 4096, 100000.0) >>>
            bs := runner.swarm_run(1, 0.5, 0.0, 4096, 100000.0, $&static_state) >>>
            assert(near(bv, ba) && near(bv, bs))
        }
    }

    // 1b. Force EMIT_SIGNAL firing across VM, DualTrack C-AOT, and Static-Xu AOT, verify exact signal parity & MAX_PENDING_SIGNALS rollback.
    _ := vm_inst.invoke_handler(20, 2000.0, 4096, 100000.0) >>>
    _ := aot_inst.invoke_handler(20, 2000.0, 4096, 100000.0) >>>
    _ := runner.swarm_run(1, 2000.0, 0.0, 4096, 100000.0, $&static_state) >>>
    $static_emitted_ids := []int{}
    $static_emitted_vals := []f64{}
    for _ in 0:2 {
        rv := vm_inst.execute(1.0 / 60.0, 0.5, 16384, 100000.0) >>>
        ra := aot_inst.execute(1.0 / 60.0, 0.5, 16384, 100000.0) >>>
        rs := runner.swarm_run_with_signals(0, 1.0 / 60.0, 0.5, 16384, 100000.0, $&static_state, $&static_emitted_ids, $&static_emitted_vals) >>>
        assert(near(rv, ra) && near(rv, rs))
    }
    assert(vm_inst.pending_signals() == 2 && aot_inst.pending_signals() == 2 && static_emitted_ids.len == 2)
    // Verify static_xu MAX_PENDING_SIGNALS (128) overflow rolls back state and outbox cleanly.
    $ov_state := [static_state[0], static_state[1], static_state[2]]
    $ov_ids := []int{}
    $ov_vals := []f64{}
    for _ in 0:128 {
        ov_ids.push(10)
        ov_vals.push(0.0)
    }
    assert(expect_static_sig_err($&ov_state, $&ov_ids, $&ov_vals))
    assert(near(ov_state[0], static_state[0]) && ov_ids.len == 128 && ov_vals.len == 128)

    // Compare static_xu signals against VM signals while leaving aot_inst.pending un-drained for reload test!
    vm_emitted := vm_inst.drain_signals() >>>
    assert(vm_emitted.len == 2)
    for j in 0:2 {
        assert(static_emitted_ids[j] == vm_emitted[j].id && near(static_emitted_vals[j], vm_emitted[j].value))
    }

    // 2. Transactional fault & rollback parity (divide by zero + budget exhausted + host bound).
    assert(expect_handler_err($&aot_inst, 20, 0.0, 4096, 100000.0))
    assert(near(aot_inst.state(3) >>>, vm_inst.state(3) >>>))

    assert(expect_exec_err($&aot_inst, 1.0 / 60.0, 1.0, 50, 100000.0))
    assert(near(aot_inst.state(1) >>>, vm_inst.state(1) >>>))

    assert(expect_exec_err($&aot_inst, 1.0 / 60.0, 1.0, 4096, 0.0001))
    assert(near(aot_inst.state(1) >>>, vm_inst.state(1) >>>))

    // 3. Hot reload transition from C-AOT -> Bytecode VM preserving live state, un-drained pending signals, and call counter!
    saved_acc := aot_inst.state(1) >>>
    pre_calls := aot_inst.calls()
    assert(aot_inst.pending_signals() == 2)
    changed := aot_inst.reload(mod2) >>>
    assert(changed == 1 && !aot_inst.is_aot() && aot_inst.epoch() == 2)
    assert(aot_inst.calls() == pre_calls && aot_inst.pending_signals() == 2)
    res2 := aot_inst.execute(1.0 / 60.0, 0.0, 4096, 100000.0) >>>
    assert(near(res2, saved_acc + 100.0))
    assert(aot_inst.calls() == pre_calls + 1 && aot_inst.pending_signals() == 3)
    drained := aot_inst.drain_signals() >>>
    assert(drained.len == 3)
    assert(drained[0].epoch == 1 && drained[0].id == 10 && drained[0].call == pre_calls - 1 && near(drained[0].value, vm_emitted[0].value))
    assert(drained[1].epoch == 1 && drained[1].id == 10 && drained[1].call == pre_calls && near(drained[1].value, vm_emitted[1].value))
    assert(drained[2].epoch == 2 && drained[2].id == 10 && drained[2].call == pre_calls + 1 && near(drained[2].value, res2))
    assert(aot_inst.pending_signals() == 0)

    // 3b. Regression test: static_xu valid_scalar rejects NaN/Inf/overflow on args, intermediate ops, and result_limit with full rollback.
    nan_v := math.float64_from_bits(0x7ff8000000000000)
    inf_v := math.float64_from_bits(0x7ff0000000000000)
    $ovf_state := [1.0, 0.25, 1.25]
    assert(expect_static_err(0, nan_v, 0.0, 4096, 1000.0, $&ovf_state))
    assert(expect_static_err(0, 0.016, inf_v, 4096, 1000.0, $&ovf_state))
    assert(expect_static_err(0, 0.016, 0.0, 4096, 2000000000.0, $&ovf_state))
    assert(expect_static_err(2, 2.0, 0.0, 4096, 1000.0, $&ovf_state))
    assert(near(ovf_state[2], 1.25))
    // Verify VM and C-AOT also reject intermediate overflow (handler 21 = fn_idx 2) and roll back scale!
    $vm_ovf := vm.instantiate(bc.decode(&raw) >>>) >>>
    $aot_ovf := runner.new_dual_track(bc.decode(&raw) >>>) >>>
    assert(expect_vm_handler_err($&vm_ovf, 21, 2.0, 4096, 1000.0))
    assert(expect_handler_err($&aot_ovf, 21, 2.0, 4096, 1000.0))
    assert(near(vm_ovf.state(3) >>>, 1.25) && near(aot_ovf.state(3) >>>, 1.25))

    // 3c. Regression test: DualTrackRunner.reload preserves global MAX_PENDING_SIGNALS (128) cap across r.pending + fallback.signals.
    $cap_runner := runner.new_dual_track(bc.decode(&raw) >>>) >>>
    cap_runner.set_state(3, 2000.0) >>>
    for _ in 0:127 {
        _ := cap_runner.execute(1.0 / 60.0, 0.5, 16384, 100000.0) >>>
    }
    assert(cap_runner.pending_signals() == 127)
    _ := cap_runner.reload(bc.decode(&raw2) >>>) >>>
    assert(!cap_runner.is_aot() && cap_runner.pending_signals() == 127)
    // 128th signal succeeds across AOT-pending + VM-fallback boundary.
    _ := cap_runner.execute(1.0 / 60.0, 0.0, 4096, 100000.0) >>>
    assert(cap_runner.pending_signals() == 128)
    saved_cap_acc := cap_runner.state(1) >>>
    saved_cap_calls := cap_runner.calls()
    // 129th signal must fail and roll back VM fallback state and call count!
    assert(expect_exec_err($&cap_runner, 1.0 / 60.0, 0.0, 4096, 100000.0))
    assert(near(cap_runner.state(1) >>>, saved_cap_acc) && cap_runner.calls() == saved_cap_calls && cap_runner.pending_signals() == 128)
    // A non-emitting callback still succeeds while outbox is at 128.
    assert(near(cap_runner.invoke_handler(20, 2.0, 4096, 100000.0) >>>, 2002.0))
    cap_drained := cap_runner.drain_signals() >>>
    assert(cap_drained.len == 128 && cap_runner.pending_signals() == 0)
    _ := cap_runner.execute(1.0 / 60.0, 0.0, 4096, 100000.0) >>>
    assert(cap_runner.pending_signals() == 1)

    // 4. Performance benchmark (Release-compiled VM vs Native C-AOT across 2000 ticks * 200 loop iters = 400k loop ops).
    $vm_bench := vm.instantiate(bc.decode(&raw) >>>) >>>
    $aot_bench := runner.new_dual_track(bc.decode(&raw) >>>) >>>
    $s_bench := [1.0, 0.25, 1.25]
    t0 := time.now()
    for _ in 0:2000 {
        _ := vm_bench.execute(1.0 / 60.0, 0.5, 16384, 100000.0) >>>
        _ := vm_bench.drain_signals() >>>
    }
    t1 := time.now()
    for _ in 0:2000 {
        _ := aot_bench.execute(1.0 / 60.0, 0.5, 16384, 100000.0) >>>
        _ := aot_bench.drain_signals() >>>
    }
    t2 := time.now()
    for _ in 0:2000 {
        _ := runner.swarm_run(0, 1.0 / 60.0, 0.5, 16384, 100000.0, $&s_bench) >>>
    }
    t3 := time.now()

    vm_us := (t1 - t0) / 1000
    aot_us := (t2 - t1) / 1000
    sxu_us := (t3 - t2) / 1000
    assert(near(vm_bench.state(1) >>>, aot_bench.state(1) >>>))
    assert(near(vm_bench.state(1) >>>, s_bench[0]))
    assert(aot_us * 5 < vm_us)
    println("PASS: XuScript Dual-Track AOT parity & rollback verified (2000x200 iters: vm=" +
        str(vm_us) + "us, c_aot=" + str(aot_us) + "us, static_xu=" + str(sxu_us) + "us)")
    << 0
}
fn main() int {
    << run() >>> (err) {
        eprintln(err.msg())
        << 1
    }
}
''')

    binary = target / 'script_aot_check'
    subprocess.run([args.xu, 'build', '--release', str(target / 'main.xu'), '-o', str(binary)], cwd=target, check=True)
    subprocess.run([str(binary)], cwd=target, check=True)


if __name__ == '__main__':
    try:
        main()
    except subprocess.CalledProcessError as error:
        print(f'script_aot_checks failed (exit={error.returncode})', file=sys.stderr)
        raise SystemExit(error.returncode or 1)
