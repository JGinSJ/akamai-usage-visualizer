# Contributing

We love pull requests from everyone. By participating in this project, you agree to abide by standard open source community guidelines.

## Getting Started
1. Fork the repository.
2. Create a feature branch (`git checkout -b feature/amazing-feature`).
3. Make your changes.
4. Commit your changes (`git commit -m 'Add some amazing feature'`).
5. Push to the branch (`git push origin feature/amazing-feature`).
6. Open a Pull Request.

## Development Guidelines
- Ensure your changes do not hardcode any sensitive credentials. Always use environment variables or Kubernetes Secrets.
- If making database schema changes, ensure they align with the [FinOps Open Cost and Usage Specification (FOCUS)](https://focus.finops.org/).
- Test your changes locally using `docker compose up --build` before submitting a PR.
