# Stack pack: Go

## Onboarding: what to look for
- Modules: each `go.mod` (multi-module repos are common; `go.work`?). Go version and toolchain directive.
- Layout: `cmd/` entrypoints, `internal/` boundaries, `pkg/` (public?), `api/` (protos/OpenAPI, generated code).
- Wiring: constructor injection (`NewX(deps...)`), functional options, wire/fx, global singletons (legacy?).
- Errors: wrapping style (`fmt.Errorf("...: %w")`), sentinel errors vs typed errors, `errors.Is/As`, error packages in use.
- Logging: `slog` / zap / zerolog / logr; structured keys convention.
- Context: passed first everywhere? Deadlines at boundaries?
- CLI framework (cobra/urfave/kong), config (viper/env/flags), HTTP router, gRPC, DB access (sqlc/gorm/pgx).
- Tests: stdlib `testing` vs testify; table-driven; fakes vs gomock/mockery; `testdata/`; envtest/testcontainers; build tags for integration/e2e.
- Codegen: `go generate`, buf, controller-gen, mockgen — and whether generated code is committed.

## Default toolchain (prefer what CI/Makefile runs)
`go build ./...` · `go vet ./...` · `golangci-lint run` (respect `.golangci.yml`) · `gofmt -l` / `goimports` · `go test ./...` · `go test -race ./...`

## Review checklist
- Errors: never ignored silently; wrapped with context once (not at every layer); no `panic` for expected errors; error strings lowercase, no punctuation.
- Interfaces: defined by the consumer, small; accept interfaces, return concrete types; no interface for a single impl without a boundary/test reason.
- Context: first param, not stored in structs; respected in loops/IO; no `context.Background()` deep in call chains.
- Concurrency: goroutines have an owner and an exit path; `errgroup` over ad-hoc WaitGroups+error vars; no data races; channels closed by the sender; mutexes not copied.
- Resources: `defer Close()` after error check; HTTP bodies closed; `time.Ticker` stopped.
- Nil safety: nil maps/pointers from lookups; typed-nil interface returns.
- API design: zero values useful; functional options only if the project uses them; exported identifiers documented.
- Tests: table-driven with `t.Run`; `t.Helper()`; `t.TempDir()`, `t.Setenv`; no sleeps — use clocks/fakes; golden files under `testdata/` with an update flag if the project does that.
- Generics only where they remove real duplication.
- Dependencies: no new module when stdlib or an existing dep covers it.

## Security
- `os/exec`: no shell; args as slice; validate anything from users/repos. Path joins with user input: `filepath.Clean` + prefix check (traversal); prefer `os.Root` (Go ≥1.24) where available.
- Files with secrets: `0600`; temp files via `os.CreateTemp`.
- HTTP clients: timeouts set; TLS verification never disabled; SSRF on user-supplied URLs.
- `text/template` vs `html/template`; YAML/JSON unmarshal into typed structs, size limits on input.
- Secrets never logged (check `slog` attrs and `%+v` of structs holding tokens).
