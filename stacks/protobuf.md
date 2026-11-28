# Stack pack: Protobuf APIs (buf, gRPC, REST via annotations, protovalidate)

APIs are designed **proto-first**: the `.proto` is the contract, REST is bound with
`google.api.http` annotations (grpc-gateway / connect / Envoy transcoding), and validation is
declared with `buf.validate` (protovalidate). Generated code is never hand-edited.

## Onboarding: what to look for
- `buf.yaml` (v2 modules, `lint` and `breaking` config, `deps` e.g. `buf.build/googleapis/googleapis`,
  `buf.build/bufbuild/protovalidate`), `buf.gen.yaml` (plugins: go, go-grpc, connect-go, grpc-gateway,
  openapiv2, ts/es), `buf.lock`. Is BSR used? Is generated code committed (where?) or generated in CI?
- Package scheme: `<org>.<domain>.v1`, directory = package path, `go_package` option convention.
- Service style: resource-oriented (AIP: Get/List/Create/Update/Delete + custom methods `:verb`) or
  RPC-style. Collect the existing exemplar service.
- REST mapping conventions: URL patterns (`/v1/{name=projects/*/things/*}`), `body: "*"` vs a field,
  `additional_bindings`, custom verbs.
- Validation: protovalidate rules on fields/messages, CEL rules, where validation runs (interceptor/middleware).
- Cross-cutting conventions: pagination (`page_size`/`page_token`/`next_page_token`), `FieldMask`
  updates, errors (`google.rpc.Status` + `ErrorInfo`/`BadRequest` details, code mapping), timestamps
  (`google.protobuf.Timestamp`), IDs/resource names, enums (`_UNSPECIFIED = 0`), etags, `request_id` idempotency.
- Field behaviour annotations (`google.api.field_behavior` REQUIRED/OUTPUT_ONLY/IMMUTABLE), resource
  annotations (`google.api.resource`), API docs from comments.
- Tests: how handlers are tested (in-process gRPC server, bufconn, connect test server), contract/golden tests of the OpenAPI output.

## Default toolchain
`buf format -d --exit-code` · `buf lint` · `buf breaking --against '.git#branch=<default>'` (or the BSR/CI
reference) · `buf generate` then `git diff --exit-code` on generated output if it's committed.

## Design checklist (used by the design phase)
- Model **resources** first, then methods. Prefer standard methods; custom methods only for real
  non-CRUD operations. Each RPC has its own `XRequest`/`XResponse` (never reuse or return bare resources
  from List; never `google.protobuf.Empty` as a request you may need to extend).
- Every REST binding is consistent with existing ones (path shape, plural nouns, `body`), and the
  HTTP verb matches semantics (GET has no body and is safe; DELETE idempotent).
- Validation rules for every input field (required, lengths, patterns, ranges, enum `defined_only`,
  `repeated` bounds) — inputs are untrusted. Server-side handlers must not re-implement what
  protovalidate already declares, and must not skip running it.
- Lists are paginated from day one with a max `page_size`; filters/order_by follow the project's syntax.
- Updates use `FieldMask` (or the project's convention), with explicit semantics for unset fields.
- Errors: choose gRPC codes precisely (`INVALID_ARGUMENT` vs `FAILED_PRECONDITION` vs `NOT_FOUND` vs
  `PERMISSION_DENIED`), with structured details; document the codes each RPC returns.
- Evolution: new fields are optional-safe; enums have `_UNSPECIFIED = 0`; use `reserved` for removed
  fields/names; never change a field's number/type/name in a released version; breaking changes go in a new
  `v2` package. `buf breaking` must pass unless the design explicitly approves a break.
- Long-running work: `google.longrunning.Operation` or the project's equivalent, not blocking RPCs.
- Every message, field, RPC and enum value has a doc comment (it becomes the API reference/OpenAPI).
- AuthZ: each RPC states which principal/permission it requires; resource names make object-level checks possible.

## Review checklist
- All Design checklist items, verified on the actual `.proto` diff.
- `buf lint`, `buf format` clean; `buf breaking` against the base is clean or the break is a settled decision.
- Generated code regenerated and committed if the project commits it; no hand edits in generated files.
- Field numbers: no reuse; `reserved` added on removals; no gaps jammed with unrelated fields.
- Naming: `lower_snake_case` fields, `UpperCamelCase` messages/services, `UPPER_SNAKE` enum values prefixed
  with the enum name; plural repeated fields; `_time`/`_id` suffix conventions of the project.
- Server: request validated before use; handler maps domain errors to the right codes; no internal error
  text leaked in `INVALID_ARGUMENT`/`INTERNAL` messages; pagination tokens opaque and tamper-safe.
- REST mapping: path variables match the request fields; no field both in path and body; query params only
  for scalar/repeated-scalar fields.
- Clients (TS/Go) use the generated types; no hand-written duplicates of API types.

## Security
- protovalidate rules on every untrusted field (sizes bound memory; patterns bound injection).
- Resource names/IDs from requests are authorized per object, not just per RPC.
- `google.protobuf.Any`/`Struct` inputs are bounded and type-checked.
- Page size and repeated field limits enforced server-side; deadlines respected.
- Sensitive fields annotated per project convention (e.g. `debug_redact`) and never logged.
