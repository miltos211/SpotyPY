# Contributing to SpotifyToYT

Thank you for your interest in contributing to SpotifyToYT!

## Getting Started

1. Fork the repository
2. Clone your fork locally
3. Create a virtual environment: `python -m venv .venv`
4. Install the project and its dependencies: `pip install -e .`
5. Create a feature branch: `git checkout -b feature-name`

## Development Setup

### Prerequisites
- Python 3.11+
- Node.js and ffmpeg
- yt-dlp
- Spotify API credentials

### Running Tests
```bash
pip install -r requirements-dev.txt
python -m pytest
```
See [tests/README.md](tests/README.md) for the fitness functions and the known-bug tests.

### Code Style
- Follow PEP 8 guidelines
- Use meaningful variable names
- Add docstrings to functions and classes
- Keep functions focused and small

## Submitting Changes

1. Ensure your code follows the project's style guidelines
2. Test your changes thoroughly
3. Update documentation if needed
4. Commit with clear, descriptive messages
5. Push to your fork and submit a pull request

## Reporting Issues

When reporting bugs, please include:
- Python version
- Operating system
- Steps to reproduce
- Expected vs actual behavior
- Error messages (if any)

## Feature Requests

We welcome feature requests! Please:
- Check if the feature already exists
- Describe the use case clearly
- Explain why it would be beneficial

## Code of Conduct

Be respectful and constructive in all interactions.