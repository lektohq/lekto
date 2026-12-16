# Helm chart

The Helm chart for Lekto's image. Installing and configuring it is on docs.lekto.dev:
[Kubernetes](https://docs.lekto.dev/start/kubernetes/). `values.yaml` describes each value.

| File | What |
| --- | --- |
| `Chart.yaml` | name and version of the chart |
| `values.yaml` | the values, each with its comment |
| `templates/deployment.yaml` | Lekto: one pod with the role `all` or `api`, or the workers (`worker`) |
| `templates/meilisearch.yaml` | the bundled Meilisearch |
| `templates/ingress.yaml`, `templates/httproute.yaml` | an Ingress or a Gateway API route |
| `templates/service.yaml`, `templates/pvc.yaml` | the Service and the claims |
| `templates/_helpers.tpl` | names, labels, and Lekto's environment from the values |

The chart names Lekto's settings (`LEKTO_…`): `backend/tests/unit/test_settings.py` fails on a
name Lekto does not know. yamllint leaves the templates out (`.yamllintignore`); check them with
Helm:

```sh
helm lint --strict docker/helm/lekto
helm template lekto docker/helm/lekto --set role=worker
```
