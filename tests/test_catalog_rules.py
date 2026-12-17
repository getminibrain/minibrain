import importlib.util
import re
from pathlib import Path
from types import ModuleType

from minibrain.models.catalog import VARIANT_FIELDS, bundled
from minibrain.serve.dialects import detect_reasoning, detect_tools

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "build_catalog.py"
TEMPLATES = Path(__file__).resolve().parent / "fixtures" / "templates"


def rules() -> ModuleType:
    spec = importlib.util.spec_from_file_location("build_catalog", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_bundled_catalogue_follows_the_rules() -> None:
    build = rules()
    entries = bundled()["entries"]
    ids = {entry["id"] for entry in entries}
    assert 35 <= len(entries) <= 100
    for entry in entries:
        assert entry["repo"].split("/", 1)[0] in build.PUBLISHERS
        assert entry["license"] in build.LICENCES
        embedding = "Embedding" in entry["capabilities"]
        architectures = build.EMBEDDING_ARCHITECTURES if embedding else build.SUPPORTED_ARCHITECTURES
        assert entry["architecture"] in architectures
        assert entry["tier"] in {"S", "M", "L", "XL"}
        assert entry["superseded_by"] is None or entry["superseded_by"] in ids
        assert "support" not in entry
        assert entry["context_tokens"] >= (512 if embedding else 4096)
        assert re.fullmatch(r"20\d\d-\d\d-\d\d", entry["released"])
        for variant in entry["variants"]:
            assert re.fullmatch(r"[0-9a-f]{40}", variant["revision"])
            assert variant["files"] and all(item["size"] > 0 for item in variant["files"])
            assert not any(item["path"].startswith("consolidated") for item in variant["files"])
            assert variant["weights_bytes"] > 0


def test_tools_and_reasoning_are_claimed_only_where_minibrain_reads_them() -> None:
    build = rules()
    candidates = {candidate["repo"]: candidate for candidate in build.CANDIDATES}
    entries = {entry["id"]: entry for entry in bundled()["entries"]}
    for entry in entries.values():
        assert entry["capabilities"] == build.capabilities_of(candidates[entry["repo"]]), entry["id"]
    for name in ("qwen3.5-4b", "qwen3.8-27b", "qwen3-coder-30b-a3b-instruct", "granite-4.2-8b", "glm-5.2", "glm-4.6"):
        template = (TEMPLATES / f"{name}.jinja").read_text()
        claims = set(entries[name]["capabilities"])
        assert ("Tools" in claims) == (detect_tools(template) is not None), name
        assert ("Reasoning" in claims) == (detect_reasoning(template) is not None), name
    gemma = (TEMPLATES / "gemma-4-31b-it.jinja").read_text()
    assert detect_tools(gemma) is None and detect_reasoning(gemma) is None
    assert {"Tools", "Reasoning"}.isdisjoint(entries["gemma-4-31b-it"]["capabilities"])


def test_gemma4_is_listed_as_a_text_model_planned_with_its_encoders() -> None:
    entries = {entry["id"]: entry for entry in bundled()["entries"]}
    for key in ("gemma-4-e2b-it", "gemma-4-e4b-it", "gemma-4-26b-a4b-it", "gemma-4-31b-it"):
        entry = entries[key]
        assert (entry["license"], entry["architecture"], entry["shape"]["encoders"]) == ("apache-2.0", "gemma4", True)
        assert "text" in entry["description"] and entry["stop_tokens"] == ["<turn|>", "<eos>"]
    assert entries["gemma-4-26b-a4b-it"]["moe"] and entries["gemma-4-26b-a4b-it"]["tier"] == "L"


def test_tiers_match_sizes_and_generations_are_kept() -> None:
    entries = {entry["id"]: entry for entry in bundled()["entries"]}
    assert entries["qwen3-0.6b"]["tier"] == "S"
    assert entries["qwen3-8b"]["tier"] == "M"
    assert entries["qwen3-30b-a3b"]["tier"] == "L"
    assert entries["gpt-oss-120b"]["tier"] == "XL"
    assert entries["gpt-oss-120b"]["variants"][0]["requires"] == {}
    assert all(entry["min_version"] for entry in entries.values())
    assert entries["qwen2.5-7b-instruct"]["superseded_by"] == "qwen3.5-9b"
    assert entries["qwen3-4b-instruct-2507"]["superseded_by"] == "qwen3.5-4b"
    assert "trainable" not in entries["qwen3-0.6b"]
    assert {entries[key]["gated"] for key in ("llama-3.1-8b-instruct", "qwen3-8b")} == {True, False}


def test_release_snapshots_rank_below_the_next_version() -> None:
    build = rules()
    order = ["2.5", "3", "3.2507", "3.5", "3.8", "4"]
    assert sorted(order, key=build.generation_key) == order
    assert build.generation_key("4.0414") < build.generation_key("4.5")


def test_each_size_has_a_current_recommended_chat_model() -> None:
    entries = bundled()["entries"]
    current = [entry for entry in entries if entry["recommended"] and not entry["superseded_by"]]
    assert {entry["tier"] for entry in current if "Chat" in entry["capabilities"]} >= {"S", "M", "L"}
    assert all(entry["recommendation"] for entry in entries if entry["recommended"])


def test_every_bundled_entry_names_and_links_its_reviewed_licence() -> None:
    build = rules()
    for entry in bundled()["entries"]:
        named = (entry["license_name"], entry["license_summary"], entry["license_url"])
        assert named == build.LICENCES[entry["license"]], entry["id"]
        assert entry["license_url"].startswith("https://")


def test_publisher_and_licence_rules_reject_outsiders() -> None:
    build = rules()
    assert build.tier(0.6, False, 1.5) == "S"
    assert build.tier(70, False, 140) == "XL"
    assert build.tier(30, True, 60) == "L"
    assert "qwen-research" not in build.LICENCES
    assert "cc-by-nc-4.0" not in build.LICENCES


def test_every_reviewed_licence_says_what_it_allows() -> None:
    from minibrain.models.rules import LICENCE_USE, LICENCES, licence_use

    assert set(LICENCE_USE) == set(LICENCES)
    assert licence_use("apache-2.0") == "commercial"
    assert licence_use("llama3.1") == "restricted"
    assert licence_use("cc-by-nc-4.0") == "non-commercial"
    assert licence_use("qwen-research") == "unknown"


def test_reseeding_drops_variants_that_left_the_snapshot(harness) -> None:
    from minibrain.models.catalog import upsert
    from minibrain.registry.models import CatalogModel, CatalogVariant

    entry = bundled()["entries"][0]
    with harness.sessions() as session:
        model = session.get(CatalogModel, entry["id"])
        assert model is not None
        extra = dict(entry["variants"][0]) | {"id": f"{entry['id']}:old"}
        model.variants.append(CatalogVariant(**{k: v for k, v in extra.items() if k in VARIANT_FIELDS}, id=extra["id"]))
        session.commit()
        upsert(session, entry)
        session.commit()
        assert session.get(CatalogVariant, f"{entry['id']}:old") is None


def test_downloaded_models_follow_a_renamed_variant(harness) -> None:
    from minibrain.models.catalog import upsert
    from minibrain.registry.models import BaseModel, CatalogModel, CatalogVariant

    entry = bundled()["entries"][0]
    current = entry["variants"][0]
    with harness.sessions() as session:
        model = session.get(CatalogModel, entry["id"])
        assert model is not None
        renamed = f"{entry['id']}:renamed"
        model.variants.append(
            CatalogVariant(**{k: v for k, v in current.items() if k in VARIANT_FIELDS}, id=renamed, position=9)
        )
        session.flush()
        session.add(
            BaseModel(
                id="pinned", source="catalog", catalog_id=entry["id"], variant_id=renamed, name="x", status="available"
            )
        )
        session.commit()
        upsert(session, entry)
        session.commit()
        assert session.get(CatalogVariant, renamed) is None
        pinned = session.get(BaseModel, "pinned")
        assert pinned is not None and pinned.variant_id == current["id"]
