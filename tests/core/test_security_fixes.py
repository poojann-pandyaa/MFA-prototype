"""The fixes for the December 2026 security test report (SEC-03 to SEC-08, SEC-13), so none of them comes back."""
import importlib.util
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.core.test_customer_app import stack  # noqa: F401  (the bank against a real in-process core)

ROOT = Path(__file__).resolve().parents[2]


def test_bank_page_may_only_submit_forms_to_itself(stack):  # noqa: F811
    csp = TestClient(stack.bank.app).get("/").headers["content-security-policy"]
    assert "form-action 'self'" in csp


def test_bank_limits_browser_features_but_lets_amfas_frame_use_the_camera(stack):  # noqa: F811
    policy = TestClient(stack.bank.app).get("/").headers["permissions-policy"]
    amfa = stack.bank.os.environ["AMFA_BASE_URL"].rstrip("/")
    assert f'camera=(self "{amfa}")' in policy and f'microphone=(self "{amfa}")' in policy
    assert "geolocation=()" in policy and "payment=()" in policy


def test_bank_sends_hsts_only_when_served_over_https(stack, monkeypatch):  # noqa: F811
    c = TestClient(stack.bank.app)
    monkeypatch.delenv("BANK_SECURE_COOKIES", raising=False)
    assert "strict-transport-security" not in c.get("/").headers
    monkeypatch.setenv("BANK_SECURE_COOKIES", "1")
    assert c.get("/").headers["strict-transport-security"] == "max-age=63072000"


@pytest.mark.parametrize("name", ["seed_demo.py", "smoke_demo.py"])
def test_demo_scripts_hold_no_password(name):
    src = (ROOT / "scripts" / name).read_text(encoding="utf-8")
    assert not re.search(r"""password["']?\s*[:=]\s*["'][^"']+["']""", src, re.I)


def test_model_downloader_opens_only_https(tmp_path):
    spec = importlib.util.spec_from_file_location("fetch_models", ROOT / "scripts" / "fetch_models.py")
    fetch = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fetch)
    secret = tmp_path / "secret"
    secret.write_text("x")
    for url in (secret.as_uri(), "http://example.com/model.onnx", "ftp://example.com/m"):
        with pytest.raises(SystemExit, match="only https"):
            fetch.download(url)


@pytest.mark.skipif(not (ROOT / "deploy").is_dir(), reason="the CI image has no deploy/ folder")
@pytest.mark.parametrize("path", ["deploy/ci/Dockerfile.test", "deploy/jenkins/Dockerfile"])
def test_build_images_say_how_they_are_checked(path):
    assert re.search(r"^HEALTHCHECK ", (ROOT / path).read_text(encoding="utf-8"), re.M)


@pytest.mark.skipif(not (ROOT / "deploy").is_dir(), reason="the CI image has no deploy/ folder")
def test_a_deployment_keeps_the_voice_checks_on():
    """SEC-14: the deployment files used to turn the spoken-words check down and set the previous model's threshold."""
    files = {n: (ROOT / "deploy" / n).read_text(encoding="utf-8") for n in ("docker-compose.yml", "vm-deploy.sh", ".env.example")}
    assert "${AMFA_VOICE_PROMPT_CHECK:-enforce}" in files["docker-compose.yml"]
    for name, text in files.items():
        assert "AMFA_VOICE_PAD_THRESHOLD" not in text, name       # the default belongs to the model (amfa/factors/voice/models.py)
        assert "advisory" not in "".join(x for x in text.splitlines() if "VOICE_PROMPT_CHECK" in x), name
    for name in ("vm-deploy.sh", ".env.example"):
        assert "AMFA_VOICE_PROMPT_CHECK=enforce" in files[name]
