# What the CI needs from you

1. **A repository.** Which GitHub repository this project should live in - a new private one or an
   existing one - with its URL. Nothing is pushed until you say so, and no account is created.

2. **One authorization route, your pick:**
   - **Self-hosted runner on this machine.** You authorize a runner registration token for that
     repository. Trade-off: the canary runs where `unshare -rn`, `ip`, `strace` and Postgres are
     already proven to work (measured: all three scenarios pass in under two seconds), but CI then
     runs on this box and executes whatever the repository asks it to.
   - **Hosted GitHub Actions.** You authorize a token, or approve a `gh auth login` device flow.
     Trade-off: cleanest separation and a familiar run page, but whether hosted runners permit the
     unprivileged user namespaces the canary needs is unverified until the first real run.

3. **Nothing else.** No payment and no third-party CI account. Branch protection is a separate
   owner action after the first green run: it will be documented as an owner step, never claimed as
   configured by me.
