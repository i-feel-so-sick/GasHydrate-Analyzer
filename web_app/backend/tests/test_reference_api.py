"""Интеграционный тест эндпоинта ``GET /api/reference``."""

from __future__ import annotations

from app.main import app
from fastapi.testclient import TestClient


def _installation_keys(payload: dict) -> list[str]:
    return [item["key"] for item in payload["installations"]]


def _gas_keys(payload: dict) -> list[str]:
    return [item["key"] for item in payload["gases"]]


def test_reference_exposes_all_installations() -> None:
    with TestClient(app) as client:
        response = client.get("/api/reference")
    assert response.status_code == 200
    data = response.json()
    assert set(_installation_keys(data)) == {
        "autoclave",
        "optical_cell",
        "cube",
        "small_setup",
        "barrel",
    }


def test_reference_exposes_all_gases_and_mixtures() -> None:
    with TestClient(app) as client:
        response = client.get("/api/reference")
    data = response.json()
    assert set(_gas_keys(data)) == {
        "r134a",
        "r32",
        "co2",
        "sf6",
        "mix_sf6_co2",
        "mix_r134a_co2",
    }


def test_reference_mixture_has_components() -> None:
    with TestClient(app) as client:
        response = client.get("/api/reference")
    data = response.json()
    mix = next(g for g in data["gases"] if g["key"] == "mix_sf6_co2")
    assert mix["is_mixture"] is True
    assert {c["key"] for c in mix["components"]} == {"sf6", "co2"}
    assert mix["default_fraction_a"] == 0.5
    assert mix["default_stoichiometric_number"] == 11.375


def test_reference_electrolytes_and_water_density() -> None:
    with TestClient(app) as client:
        response = client.get("/api/reference")
    data = response.json()
    assert {e["key"] for e in data["electrolytes"]} == {"nacl", "lioh", "licl"}
    nacl = next(e for e in data["electrolytes"] if e["key"] == "nacl")
    assert nacl["molar_mass_kg_mol"] == 0.05844
    assert data["water_density_kg_m3"] == 1000.0


def test_reference_exposes_default_stoichiometry() -> None:
    with TestClient(app) as client:
        response = client.get("/api/reference")
    data = response.json()
    co2 = next(g for g in data["gases"] if g["key"] == "co2")
    sf6 = next(g for g in data["gases"] if g["key"] == "sf6")
    assert co2["hydrate_structure"] == "ks_i"
    assert co2["default_stoichiometric_number"] == 5.75
    assert sf6["hydrate_structure"] == "ks_ii"
    assert sf6["default_stoichiometric_number"] == 17.0


def test_autoclave_has_three_required_channels() -> None:
    with TestClient(app) as client:
        response = client.get("/api/reference")
    data = response.json()
    autoclave = next(inst for inst in data["installations"] if inst["key"] == "autoclave")
    roles = {channel["role"] for channel in autoclave["channels"]}
    assert roles == {"pressure", "gas_temperature", "liquid_temperature"}
    assert all(channel["required"] for channel in autoclave["channels"])


def test_cube_is_stub_with_no_methods() -> None:
    with TestClient(app) as client:
        response = client.get("/api/reference")
    data = response.json()
    cube = next(inst for inst in data["installations"] if inst["key"] == "cube")
    assert cube["channels"] == []
    assert cube["methods"] == []
