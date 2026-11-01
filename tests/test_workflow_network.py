import pytest

from platform_core.workflow_config import local_docker_network


@pytest.fixture(autouse=True)
def isolated_config(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("IDP_DOCKER_NETWORK", raising=False)
    return tmp_path


def test_existing_launches_keep_their_default_network():
    assert local_docker_network() == "idp-local_default"


def test_separate_runtime_selects_its_own_network_from_config(isolated_config):
    (isolated_config / ".env").write_text("IDP_DOCKER_NETWORK=idp-new-012345abcdef\n")
    assert local_docker_network() == "idp-new-012345abcdef"


def test_explicit_environment_selection_overrides_the_configured_network(isolated_config, monkeypatch):
    (isolated_config / ".env").write_text("IDP_DOCKER_NETWORK=idp-old-test\n")
    monkeypatch.setenv("IDP_DOCKER_NETWORK", "idp-new-test")
    assert local_docker_network() == "idp-new-test"


@pytest.mark.parametrize("network", ["host", "none", "bridge", "container:other", "", "idp-test\nother"])
def test_network_modes_and_ambiguous_names_refuse(monkeypatch, network):
    monkeypatch.setenv("IDP_DOCKER_NETWORK", network)
    with pytest.raises(ValueError, match="named idp- Docker network"):
        local_docker_network()


def test_unassigned_config_value_does_not_silently_select_the_old_network(isolated_config):
    (isolated_config / ".env").write_text("IDP_DOCKER_NETWORK\n")
    with pytest.raises(ValueError, match="named idp- Docker network"):
        local_docker_network()
