# Stack pack: Rust

## Onboarding: what to look for
- Workspace layout (`Cargo.toml` `[workspace]`), crate boundaries, `pub` vs `pub(crate)` discipline, feature flags.
- Error handling: `thiserror` for libraries, `anyhow`/`eyre` for binaries? Custom error enums per crate?
- Async runtime (tokio?), tracing vs log, CLI (clap), serde conventions.
- Tests: unit in-module `#[cfg(test)]`, integration in `tests/`, proptest/insta snapshots, mocks (mockall) vs trait fakes.

## Default toolchain
`cargo build --all-targets` · `cargo clippy --all-targets -- -D warnings` · `cargo fmt --check` · `cargo test` · (`cargo deny check` / `cargo audit` if configured)

## Review checklist
- No `unwrap()`/`expect()` on fallible paths outside tests/infallible invariants (document invariant in `expect` message).
- Errors carry context; library errors are typed; no stringly-typed errors across crate boundaries.
- Ownership: avoid needless `clone()`; borrow where possible; `Arc<Mutex<_>>` only when shared mutation is real.
- Traits at boundaries for testability, consistent with the crate's existing pattern; no trait with a single impl without reason.
- Async: no blocking calls in async context (`spawn_blocking`); no holding `std::sync::Mutex` guards across `.await`; cancellation-safe `select!` branches.
- `unsafe`: justified with a `// SAFETY:` comment; minimized.
- Public API: `#[must_use]` where results matter; non-exhaustive enums if the crate does that.
- Clippy clean, no blanket `#[allow]`.

## Security
- `std::process::Command` with args, never via shell; path traversal on user paths; integer overflow in size calculations (`checked_*`); deserialization limits; secrets wrapped (`secrecy`) if the project does that; dependency additions vetted (`cargo deny`).
