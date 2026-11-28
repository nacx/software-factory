# Stack pack: Terraform (and Helm/k8s/CI infra)

## Onboarding: what to look for
- Layout: root modules per environment/account vs workspaces vs Terragrunt; shared modules dir; remote state backend and locking.
- Provider and module version pinning conventions; required_version.
- Naming, tagging/labels conventions (default_tags?), variable/output conventions (descriptions, types, validation), `locals` usage.
- How secrets get in (SSM/Secrets Manager/Vault/SOPS) — never as plain variables.
- Static analysis in CI: `terraform fmt`, `validate`, tflint (+ rules), trivy/tfsec/checkov, infracost; Helm: `helm lint`, kubeconform; Actions: actionlint/zizmor.
- Recipes: how a new service/env/resource is usually added (which module, which env files).

## Default toolchain (safe, no credentials)
`terraform fmt -check -recursive` · `tflint --recursive` · `trivy config .` / `checkov -d .` (if installed) · `helm lint` · `actionlint`. Never `plan`/`apply` from the factory.

## Review checklist
- Use existing modules; no copy-paste across environments — differences go in variables.
- Versions pinned (providers `~>`, modules by tag/ref); no floating `latest`.
- Variables typed, described, validated; sensitive outputs/variables marked `sensitive`.
- `for_each` over `count` for collections of named things (stable addresses); `moved` blocks for refactors; no accidental replacement of stateful resources (`prevent_destroy` on critical data).
- Naming/tags consistent with the project; resources discoverable per environment.
- Helm: values documented, resources/limits set, probes, image tags pinned (digest if the project does), templates DRY via helpers.
- CI workflows: least `permissions:`, actions pinned by SHA, no `${{ github.event.* }}` interpolated into `run:`, `pull_request_target` handled safely.

## Security
- IAM least privilege: no `*` actions/resources without justification + scoping conditions; no long-lived keys where roles/OIDC are possible.
- No public buckets/ingress `0.0.0.0/0` unless intended and documented; encryption at rest (KMS) and TLS in transit; logging/audit on.
- k8s: non-root, read-only root fs, drop capabilities, no `hostPath`/`privileged`, scoped RBAC, NetworkPolicies, secrets not in values files.
- State contains secrets → backend encrypted and access-restricted.
