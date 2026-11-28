# Conventions

Each rule: the rule, why (if known), and an exemplar to imitate.

## Cross-cutting

### Errors
### Logging & observability
### Configuration
### Context, cancellation, concurrency
### Validation
### Naming & package layout

## Per stack

### Go
### Rust
### TypeScript / frontend
### Terraform

### API / Protobuf
- Package & versioning:
- REST mapping (`google.api.http`):
- Validation (protovalidate):
- Pagination / field masks / errors:
- Codegen (buf.gen.yaml, committed?):
- Breaking-change policy (`buf breaking` against):
- Exemplar service:

## Testing

- Frameworks:
- Layout:
- Style (table-driven, fakes vs mocks, fixtures):
- Exemplar tests:

## Do NOT imitate (legacy → canonical)

| Legacy pattern | Where it still lives | Use instead |
|----------------|----------------------|-------------|
