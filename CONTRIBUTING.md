# Contributing

Create a branch, push it and open a pull request into `main`. Keep your branch current and wait for the `verify` check to pass. Use [private reporting](SECURITY.md) for suspected vulnerabilities. Contributions are submitted under the [MIT License](LICENSE).

Use Python 3.12 with uv sync --frozen. Create an isolated branch and a disposable local stack. Start with a regression test for each behavior change. For database changes add a new Alembic revision and describe rollback safety. Use bound SQL parameters, integer paise and explicit ownership checks. Keep provider I/O outside financial transactions. Run make lint and make test, update the API reference and document observed limitations. Never include .env, inbox dumps, private data or real payment identifiers.
