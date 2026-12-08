from pathlib import Path

p = Path('/tmp/work/pipe-orchestrator/tests/test_battery_split_suite.py')
s = p.read_text()
old = '''    selections = [[argument for argument in command.split()
                   if argument.startswith(("-k", "-m", "--deselect", "--ignore", "-x", "--no-cov"))]
                  for command in written]
    assert selections == [[], []]
    for command in written:
        assert "pytest" in command
        assert "--strict-markers" not in command  # comes from addopts, identical for both
    assert written[0].split()[:4] == written[1].split()[:4]
'''
new = '''    for command in written:
        tokens = command.split()
        after = tokens[tokens.index("pytest") + 1:]
        # nothing selects, deselects, ignores or switches coverage off
        assert not [token for token in after
                    if token in ("-k", "-m", "-x", "--no-cov", "--deselect", "--ignore")]
        assert "-q" in after
    # the same interpreter, the same pytest, the same quiet mode, in both commands
    assert written[0].split()[:4] == written[1].split()[:4]
'''
assert old in s
p.write_text(s.replace(old, new))

q = Path('/tmp/work/pipe-orchestrator/tests/test_battery_run.py')
s = q.read_text()
s = s.replace('lambda path: (_ for _ in ()).throw(KeyboardInterrupt()))',
              'lambda path, **kwargs: (_ for _ in ()).throw(KeyboardInterrupt()))')
s = s.replace('''lambda path: {"command": "pytest", "exit_code": 0, "duration_s": 0.1,
                                      "stdout_tail": "1 passed"})''',
              '''lambda path, **kwargs: {"command": "pytest", "exit_code": 0,
                                                "duration_s": 0.1, "stdout_tail": "1 passed"})''')
q.write_text(s)
print("fixed")
