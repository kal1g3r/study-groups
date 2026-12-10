# Study Groups

## Commands
- Install runtime: python -m pip install -r requirements.txt
- Run locally: python -m flask --app src.web:create_app run --port 8000
- Install tests: python -m pip install -r requirements-dev.txt, then python -m playwright install chromium and npm ci.
- Test and report coverage: npm run coverage; then npm run coverage:services.
- Verify MCP: node mcp-server/check.mjs -- python -m src.mcp
- Seed example groups: python -m src.seed

## Conventions
Keep HTTP handlers in src/web.py, business rules in src/services.py, model selection in src/recommend.py. Number schema changes. Trace changed behavior to an AC and its test. Keep user-facing text Bulgarian.

## Always ask before
- Publishing to a public service or changing the registered repository address.
- Removing real user data from a persistent deployment.
- Introducing a paid provider or a change that sends additional user data to a provider.

## The MCP server
Project tools in src/mcp.py use the existing HTTP endpoint, shared service rule and a regular user's bearer token. Keep stdout reserved for JSON-RPC. Never commit credentials or browser session tokens.
