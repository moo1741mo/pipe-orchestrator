"""Smoke test: the production plan assembly now carries nine design gates, four with a toolchain mount."""
import sys

sys.path.insert(0, '/home/sandbox/pipe-orchestrator/src')
from pipe import stage_gates  # noqa: E402

artifacts = {
    'design/screens/order-create.html': b'<html></html>',
    'prd.json': b'{}',
}
plan = stage_gates.plan_for_stage('design', artifacts, tool_version='python 3.10.12')
print('gates in plan:', len(plan.specs))
for spec in plan.specs:
    print('  ' + spec.gate_id + ' v' + str(spec.version) + ' limits=' + str(spec.limits) +
          ' mounts=' + str(len(spec.mounts)))
    if spec.mounts:
        print('      tool=' + spec.tool_version)
print('files in plan:', len(plan.files))
print('g2_01 producer present:', any(name == 'gates/g2_01_axe.cjs' for name, _ in plan.files))
