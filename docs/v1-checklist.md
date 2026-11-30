# v1 test checklist

Hands-on checks for the v1 features, one section per feature, in the order they were merged. Each step says what to
do and what you should see. **[GPU]** needs an NVIDIA machine (the GPU day), **[cluster]** a Kubernetes cluster,
**[paid]** an account with an outside provider. Tick a step when it behaves as described; note anything that does not.

## Deployment: Docker Compose, Helm and alert rules

Docs: `docs/install/compose.md`, `docs/install/kubernetes.md`, `docs/observability/alerts.md`.

- [ ] **[GPU]** On a GPU VM, follow `compose.md` › "Start the services" (`deploy/compose/`). `main` and `gateway` turn
  healthy, the worker prints an approval code, and after you approve it `gpu-01` appears in pool `gpu` under
  Infrastructure › Machines.
- [ ] **[GPU]** Deploy a model to pool `gpu` and call `http://127.0.0.1:8100/v1`. You get an answer, and the call is
  listed under Monitoring › Requests.
- [ ] **[GPU]** Restart `main` while calls run. The gateway keeps answering.
- [ ] In a fresh folder with `COMPOSE_PROFILES=postgres`, start the stack. Infrastructure › Setup shows Postgres.
- [ ] **[cluster]** `helm install` the chart in `deploy/helm/minibrain` with the default values, print the setup link
  and approve `minibrain-worker-gpu-0`. The worker pod holds one GPU.
- [ ] **[cluster]** Install with a copy of `values-postgres.yaml`. Both mains become ready, and Infrastructure ›
  Setup › Background loops shows one leader.
- [ ] **[cluster]** With the Prometheus Operator, turn on the chart's `metrics` values. Prometheus targets list
  `minibrain` and `minibrain-gateways`; deleting a gateway pod fires `MinibrainGatewayDown`.
- [ ] Run `promtool test rules deploy/prometheus/minibrain-alerts.test.yaml`. It prints SUCCESS.
- [ ] Open `/metrics` with metrics turned on and a problem showing on Home › Health. `minibrain_problems` counts it
  under its kind.
