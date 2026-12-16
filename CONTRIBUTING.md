# Contributing

BortyDota is a solo project, but issues and pull requests are welcome.

- Open an issue first for anything bigger than a small fix.
- Run the checks CI runs before you push: `ruff check .`, `pytest`, `node --test tests/*.test.mjs`, `npm run typecheck`, `npm test` (see `.github/workflows/ci.yml`).
- Keep changes small and focused. No new dependencies without a reason.
- Never commit keys, tokens, `.env` files or `.dev.vars`. Never commit raw match dumps or `data/`.
- By contributing you agree your work is released under the AGPL-3.0.

Security problems: see `SECURITY.md`, not a public issue.
