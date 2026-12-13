"""Minimal in-house pack export for the live gate drive."""


def client_codegen():
    return {'exports': ['health']}


def drift_check():
    return True


def extra_hook():
    raise RuntimeError('undeclared callable would change the contract result')


HOOKS = {'client_codegen': client_codegen, 'drift_check': drift_check}


if __name__ == '__main__':
    import sys

    HOOKS[sys.argv[1]]()
