# Playwright Pytest Framework

This repository contains a **production-style UI test automation framework** built using **Python, Playwright, and Pytest**.  
It is designed to demonstrate **clean architecture, maintainability, and real-world automation practices**, rather than demo or course-based examples.

The framework focuses on simplicity, clarity, and scalability—showing how a senior automation engineer would structure a Playwright-based test project.

---

## Technology Stack
- Python  
- Playwright  
- Pytest  
- Pytest Fixtures  
- Page Object Model (POM)  

---

## Key Design Principles
- Clear separation between test logic and UI interactions using Page Object Model
- Centralized browser and page lifecycle management via Pytest fixtures
- Environment-based configuration to avoid hard-coded values
- Automatic screenshot capture on test failure for easier debugging
- Minimal and readable test cases that scale well in team environments
- Clean repository structure suitable for CI/CD integration

---

## Project Structure
```
Playwright-pytest-framework/
├── tests/               # Test cases
├── pages/               # Page Object classes
├── config/              # Environment configuration
├── screenshots/         # Screenshots captured on failures
├── conftest.py          # Pytest fixtures and hooks
├── pytest.ini           # Pytest configuration
├── requirements.txt     # Dependencies
└── README.md
```

---

## Setup and Execution

### Install dependencies
```bash
pip install -r requirements.txt
playwright install
```

### Run tests
```bash
pytest
```

---

## Environment Configuration

Tests run against the **QA environment by default**.

You can switch environments using an environment variable:
```bash
ENV=prod pytest
```

All environment values are managed centrally to keep tests clean and flexible.

---

## Example Test
```python
def test_smoke(page):
    home = HomePage(page)
    home.open()
    assert home.get_title() == "Example Domain"
```
Tests focus on **behavior and intent**, not low-level browser commands.

---

## Failure Handling
When a test fails:
- A screenshot is automatically captured
- Screenshots are stored in the `screenshots/` directory
- This helps with faster debugging and root-cause analysis

---

## Purpose
This framework exists to showcase:
- Real-world Playwright + Pytest usage
- Automation framework design skills
- Maintainability over complexity
- How a clean test framework evolves incrementally in a professional environment

---

## Author
**Sumit Narang**  
Senior QA / Automation Engineer
