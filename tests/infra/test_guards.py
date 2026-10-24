import pytest

from infra import guards


def test_local_refuses_without_orbstack_context():
    with pytest.raises(SystemExit, match="orbstack"):
        guards.check_local(["gke_prod", "munchies-production"], localstack_ok=True)


def test_local_refuses_without_localstack():
    with pytest.raises(SystemExit, match="LocalStack"):
        guards.check_local(["orbstack", "gke_prod"], localstack_ok=False)


def test_local_accepts_orbstack_and_localstack():
    guards.check_local(["gke_prod", "orbstack"], localstack_ok=True)


def test_aws_refuses_missing_profile():
    with pytest.raises(SystemExit, match="AWS_PROFILE"):
        guards.check_aws({"CONFIRM_REAL_AWS": "yes"})


def test_aws_refuses_default_profile():
    with pytest.raises(SystemExit, match="default"):
        guards.check_aws({"AWS_PROFILE": "default", "CONFIRM_REAL_AWS": "yes"})


def test_aws_refuses_without_confirm():
    with pytest.raises(SystemExit, match="CONFIRM_REAL_AWS"):
        guards.check_aws({"AWS_PROFILE": "fraud-personal"})


def test_aws_accepts_named_profile_with_confirm():
    guards.check_aws({"AWS_PROFILE": "fraud-personal", "CONFIRM_REAL_AWS": "yes"})


def test_token_required_and_never_echoed(tmp_path):
    with pytest.raises(SystemExit) as refusal:
        guards.check_token({}, tmp_path / ".env")
    assert "LOCALSTACK_AUTH_TOKEN" in str(refusal.value)


def test_token_from_environment(tmp_path):
    guards.check_token({"LOCALSTACK_AUTH_TOKEN": "ls-secret-value"}, tmp_path / ".env")


def test_token_from_dotenv_file(tmp_path):
    dotenv = tmp_path / ".env"
    dotenv.write_text("OTHER=1\nLOCALSTACK_AUTH_TOKEN=ls-secret-value\n")
    guards.check_token({}, dotenv)


def test_empty_token_in_dotenv_is_refused(tmp_path):
    dotenv = tmp_path / ".env"
    dotenv.write_text("LOCALSTACK_AUTH_TOKEN=\n")
    with pytest.raises(SystemExit, match="LOCALSTACK_AUTH_TOKEN"):
        guards.check_token({}, dotenv)
