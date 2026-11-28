# Stack pack: TypeScript / web frontend

## Onboarding: what to look for
- Package manager & workspace (npm/pnpm/yarn workspaces), framework (React/Next/Vite/…), TS strictness (`tsconfig` `strict`).
- Component library / design system (in-house components dir, MUI, Radix, shadcn, Tailwind tokens…) — catalogue it in `abstractions.md` → UI components.
- Data fetching (React Query/SWR/RTK Query/fetch wrappers), API client generation (OpenAPI/gRPC-web), state management, routing, forms & validation (react-hook-form/zod).
- Styling approach and theming; i18n.
- Tests: Vitest/Jest, Testing Library, Playwright/Cypress e2e, MSW for API mocking, Storybook.

## Default toolchain
from `package.json` scripts: `lint`, `typecheck` (or `tsc --noEmit`), `test`, `build`, `e2e`; formatter (prettier/biome) check mode.

## Review checklist
- Types: no `any`/non-null `!`/`as` casts to silence errors; types derived from the API schema rather than re-declared; discriminated unions for states.
- Components: reuse existing components; small, presentational vs container split as the project does; no prop drilling where the project uses context/stores; keys stable.
- Hooks: rules of hooks; effect dependencies correct; no data fetching in effects if a query lib is used; cleanup subscriptions/timers.
- State: server state in the query cache, not duplicated in local state; derived state computed, not stored.
- Every async UI path handles loading/empty/error.
- Accessibility: semantic elements, labels, keyboard, focus; images have alt.
- Tests via Testing Library queries by role/label (not test ids unless the project does that); MSW over mocking fetch; no snapshot-only tests for behavior.
- Bundle: no heavy new deps for trivial needs; lazy-load large routes if the project does.
- Node/CLI TypeScript: same type rules; async errors handled; process exit codes.

## Security
- No `dangerouslySetInnerHTML`/`innerHTML` with untrusted data; URL handling (`javascript:` links); tokens not in localStorage if the project uses cookies; CSRF consistent with backend; no secrets in client bundles/env vars exposed to the browser (`VITE_`/`NEXT_PUBLIC_`); dependency additions vetted.
