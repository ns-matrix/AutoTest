.PHONY: bundle
bundle:
	python -m pip download --only-binary=:all: -r requirements.lock -d vendor/wheels
	python -m pip install -r requirements.lock
	python -m pip wheel --no-deps --no-build-isolation -w vendor/wheels .
	PLAYWRIGHT_BROWSERS_PATH="$(CURDIR)/vendor/browsers" python -m playwright install chromium
