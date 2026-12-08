"""Tests for the `haywire init` project scaffolding command."""

from __future__ import annotations

from pathlib import Path

import pytest
import toml

from haywire.core.marketstall import derive_heaps


@pytest.fixture
def fake_home(tmp_path, monkeypatch):
    """Redirect Path.home() to a tmp dir so user-global config writes are sandboxed.

    Patches haywire_studio.config.GLOBAL_CONFIG_DIR (captured at import time)
    and haybale_marketplace.config.GLOBAL_MARKETPLACE_DIR (now lives there).
    """
    fake = tmp_path / "fake-home"
    fake.mkdir()
    monkeypatch.setenv("HOME", str(fake))
    monkeypatch.setattr("pathlib.Path.home", lambda: fake)

    # Redirecting HOME also hides the user's ~/.gitconfig, so the scaffold's
    # `git commit` has no author identity and dies with "Author identity
    # unknown" (exit 128). Supply one through the environment: it applies to
    # the sandboxed commit only and never writes to the real git config.
    monkeypatch.setenv("GIT_AUTHOR_NAME", "Haywire Test")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "test@haywire.invalid")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "Haywire Test")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "test@haywire.invalid")

    import haywire_studio.config as cfg

    fake_haywire = fake / ".haywire"
    monkeypatch.setattr(cfg, "GLOBAL_CONFIG_DIR", fake_haywire)

    import haybale_marketplace.config as mp_cfg

    global_mp_dir = fake_haywire / "db" / "haybale_marketplace"
    global_mp_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(mp_cfg, "GLOBAL_MARKETPLACE_DIR", global_mp_dir)
    mp_cfg.ensure_marketplace_config()
    return fake


@pytest.fixture
def scaffold_project(tmp_path, monkeypatch, fake_home):
    """Scaffold a project in a temp directory and return the project path."""
    monkeypatch.chdir(tmp_path)

    from haywire_studio.init import init_project

    init_project("test-project", auto_sync=False)

    return tmp_path / "test-project"


@pytest.fixture
def scaffold_project_dev(tmp_path, monkeypatch, fake_home):
    """Scaffold a project with --dev pointing to this repo."""
    monkeypatch.chdir(tmp_path)

    from haywire_studio.init import _get_dev_repo_root, init_project

    init_project("test-project-dev", auto_sync=False, dev_repo=_get_dev_repo_root())

    return tmp_path / "test-project-dev"


@pytest.fixture
def scaffold_project_with_fake_home(tmp_path, monkeypatch, fake_home):
    """Like scaffold_project, but with a sandboxed user-global home."""
    monkeypatch.chdir(tmp_path)
    from haywire_studio.init import init_project

    init_project("test-project", auto_sync=False)
    return tmp_path / "test-project"


class TestProjectStructure:
    """Verify that all expected directories and files are created."""

    def test_init_writes_no_haywire_folder(self, scaffold_project):
        """A project's .haywire/ is local (ADR 0096): the studio creates it, init commits none of it."""
        assert not (scaffold_project / ".haywire").exists()


class TestComponentFolders:
    """Verify every component folder the generated library registers exists."""

    def test_macros_folder_holds_documents_not_python(self, scaffold_project):
        """A macro is a .hwm graph document, so the folder is not a package."""
        macros = scaffold_project / "barn" / "hay-test-project" / "hay_test_project" / "macros"
        assert (macros / ".gitkeep").is_file()
        assert not (macros / "__init__.py").exists()


class TestProjectPyproject:
    """Verify the generated project pyproject.toml content."""

    def test_dependencies(self, scaffold_project):
        from haywire_studio.init import _release_pin

        data = toml.loads((scaffold_project / "pyproject.toml").read_text())
        deps = data["project"]["dependencies"]
        assert f"haywire-studio{_release_pin()}" in deps
        assert "haybale-core>=1.0.0" not in deps

    def test_studio_baseline_dependency(self, scaffold_project):
        """The scaffold is the ONLY thing that guarantees a working studio.

        haywire-studio deliberately does not depend on haybale-studio (that
        edge closed a cycle — see .insights/project_app_library_dependency_direction.md),
        so the haybale-studio_* farmhand baseline and the AppSettingsSurface panels
        reach an install through this line alone. Drop it and a scaffolded
        project starts with no settings panels and no MCP tools.
        """
        from haywire_studio.init import _release_pin

        data = toml.loads((scaffold_project / "pyproject.toml").read_text())
        assert f"haybale-studio{_release_pin()}" in data["project"]["dependencies"]

    def test_essential_libraries_are_installed_by_default(self, scaffold_project):
        """Core nodes, the graph editor and haystack ship with a new project, so patching works at once."""
        from haywire_studio.init import _release_pin

        deps = toml.loads((scaffold_project / "pyproject.toml").read_text())["project"]["dependencies"]
        for library in ("haybale-core", "haybale-graph-editor", "haybale-haystack"):
            assert f"{library}{_release_pin()}" in deps


class TestLibraryPyproject:
    """Verify the generated library pyproject.toml content."""

    def test_entry_point(self, scaffold_project):
        data = toml.loads((scaffold_project / "barn" / "hay-test-project" / "pyproject.toml").read_text())
        eps = data["project"]["entry-points"]["haywire.libraries"]
        assert eps["test-project"] == "hay_test_project:Library"


class TestLibraryHaybaleToml:
    """Verify the generated library haybale.toml content."""

    def _read(self, scaffold_project):
        return toml.loads(
            (
                scaffold_project / "barn" / "hay-test-project" / "hay_test_project" / "haybale.toml"
            ).read_text()
        )

    def test_version_matches_pyproject(self, scaffold_project):
        """The two files must agree from the first write — nothing else
        reconciles them until the author's first version bump.
        """
        pyproject = toml.loads(
            (scaffold_project / "barn" / "hay-test-project" / "pyproject.toml").read_text()
        )
        data = self._read(scaffold_project)
        assert data["version"] == pyproject["project"]["version"]


class TestLibraryInit:
    """Verify the generated library __init__.py registers all component types."""

    def test_project_lint_bans_internal_imports(self, scaffold_project):
        """The project's ruff config points a library's imports at the Author API (ADR 0084)."""
        ruff = toml.loads((scaffold_project / "pyproject.toml").read_text())["tool"]["ruff"]["lint"]
        assert "TID251" in ruff["extend-select"]
        assert set(ruff["flake8-tidy-imports"]["banned-api"]) == {
            "haywire.core",
            "haywire.ui",
            "haywire.barn",
        }


class TestProjectHeaps:
    """The project's own library is a heap, derived from pyproject.toml (ADR 0096)."""

    def test_heap_path_is_this_checkout(self, scaffold_project):
        (heap,) = derive_heaps(scaffold_project)
        assert Path(heap["path"]) == (scaffold_project / "barn" / "hay-test-project").resolve()


class TestDevMode:
    """`haywire init --dev` adds editable source paths to the project's root pyproject."""

    def test_project_has_sources(self, scaffold_project_dev):
        data = toml.loads((scaffold_project_dev / "pyproject.toml").read_text())
        sources = data["tool"]["uv"]["sources"]
        assert "haywire-studio" in sources
        assert "haywire-core" in sources
        assert "haybale-core" in sources
        assert "haybale-studio" in sources
        assert "haybale-graph-editor" in sources
        assert "haybale-haystack" in sources

    def test_source_paths_are_relative_to_the_project_and_exist(self, scaffold_project_dev):
        data = toml.loads((scaffold_project_dev / "pyproject.toml").read_text())
        for pkg in ["haywire-studio", "haywire-core"]:
            path = data["tool"]["uv"]["sources"][pkg]["path"]
            assert not Path(path).is_absolute()
            assert (scaffold_project_dev / path).is_dir()

    def test_library_carries_no_sources(self, scaffold_project_dev):
        """The root's sources cover the library, so the dev links live in one file."""
        data = toml.loads(
            (scaffold_project_dev / "barn" / "hay-test-project-dev" / "pyproject.toml").read_text()
        )
        assert "sources" not in data.get("tool", {}).get("uv", {})


class TestLibBasename:
    """_lib_basename lowercases and strips a leading hay-/haybale- prefix so
    library names aren't doubled and everything under barn/ is lowercase.
    """

    def test_strips_hay_hyphen_prefix(self):
        from haywire_studio.init import _lib_basename

        assert _lib_basename("hay-weather") == "weather"

    def test_only_strips_leading_prefix(self):
        from haywire_studio.init import _lib_basename

        # An internal occurrence is not a prefix and must be preserved.
        assert _lib_basename("my-haybale-thing") == "my-haybale-thing"


class TestResolveDistname:
    """_resolve_distname: hay-<base> by default, --distname verbatim as override."""

    def test_default_prefixes_hay(self):
        from haywire_studio.init import _resolve_distname

        assert _resolve_distname("weather", None) == "hay-weather"

    def test_default_strips_legacy_haybale_prefix(self):
        from haywire_studio.init import _resolve_distname

        assert _resolve_distname("haybale-weather", None) == "hay-weather"

    def test_override_bypasses_hay_automatism_entirely(self):
        """--distname is the author's escape hatch — even haybale-* is allowed
        through verbatim, on purpose.
        """
        from haywire_studio.init import _resolve_distname

        assert _resolve_distname("weather", "haybale-weather") == "haybale-weather"


class TestValidateSlug:
    @pytest.mark.parametrize(
        "bad",
        ["My-App", "my_app", "my app", "1abc", "-abc", "abc-", "abc!", "", "abc.def"],
    )
    def test_rejects_invalid_slugs(self, bad):
        from haywire_studio.init import InvalidSlugError, _validate_slug

        with pytest.raises(InvalidSlugError):
            _validate_slug(bad, "project name")


class TestValidateProjectName:
    """Eased relative to _validate_slug: uppercase is allowed in the project
    name (it's a directory/display name, not a pip distribution name).
    """

    def test_accepts_uppercase(self):
        from haywire_studio.init import _validate_project_name

        _validate_project_name("My-App")  # must not raise

    @pytest.mark.parametrize(
        "bad",
        ["my_app", "My App", "1abc", "-abc", "abc-", "abc!", "", "abc.def"],
    )
    def test_rejects_invalid_names(self, bad):
        from haywire_studio.init import InvalidSlugError, _validate_project_name

        with pytest.raises(InvalidSlugError):
            _validate_project_name(bad)


class TestHayPrefixNotDoubled:
    """`haywire init hay-weather` must not yield a hay-hay-* library."""

    @pytest.fixture
    def prefixed_project(self, tmp_path, monkeypatch, fake_home):
        monkeypatch.chdir(tmp_path)
        from haywire_studio.init import init_project

        init_project("hay-weather", auto_sync=False)
        return tmp_path / "hay-weather"

    def test_library_dir_not_doubled(self, prefixed_project):
        assert (prefixed_project / "barn" / "hay-weather").is_dir()
        assert not (prefixed_project / "barn" / "hay-hay-weather").exists()

    def test_project_name_kept_verbatim(self, prefixed_project):
        data = toml.loads((prefixed_project / "pyproject.toml").read_text())
        assert data["project"]["name"] == "hay-weather-dev"


class TestLegacyHaybalePrefixStripped:
    """`haywire init haybale-weather` yields hay-weather, not hay-haybale-weather."""

    @pytest.fixture
    def prefixed_project(self, tmp_path, monkeypatch, fake_home):
        monkeypatch.chdir(tmp_path)
        from haywire_studio.init import init_project

        init_project("haybale-weather", auto_sync=False)
        return tmp_path / "haybale-weather"

    def test_library_dir_is_hay_prefixed(self, prefixed_project):
        assert (prefixed_project / "barn" / "hay-weather").is_dir()
        assert not (prefixed_project / "barn" / "hay-haybale-weather").exists()


class TestDistnameOverride:
    """`haywire init <name> --distname <distname>` bypasses the hay- automatism."""

    @pytest.fixture
    def overridden_project(self, tmp_path, monkeypatch, fake_home):
        monkeypatch.chdir(tmp_path)
        from haywire_studio.init import init_project

        init_project("my-app", auto_sync=False, distname="acme-weather")
        return tmp_path / "my-app"

    def test_library_dir_uses_distname(self, overridden_project):
        assert (overridden_project / "barn" / "acme-weather").is_dir()
        assert not (overridden_project / "barn" / "hay-my-app").exists()

    def test_root_project_name_kept_verbatim(self, overridden_project):
        """The root project name is driven by projectname, never by --distname,
        unless they happen to collide.
        """
        data = toml.loads((overridden_project / "pyproject.toml").read_text())
        assert data["project"]["name"] == "my-app"

    def test_distname_colliding_with_projectname_gets_dev_suffix(self, tmp_path, monkeypatch, fake_home):
        monkeypatch.chdir(tmp_path)
        from haywire_studio.init import init_project

        init_project("my-app", auto_sync=False, distname="my-app")
        data = toml.loads((tmp_path / "my-app" / "pyproject.toml").read_text())
        assert data["project"]["name"] == "my-app-dev"


class TestNameSanitization:
    """Verify project names are correctly sanitized for Python modules."""

    def test_existing_dir_exits(self, tmp_path, monkeypatch, fake_home):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "existing").mkdir()
        from haywire_studio.init import init_project

        with pytest.raises(SystemExit):
            init_project("existing", auto_sync=False)


class TestUppercaseProjectName:
    """The project name may carry uppercase letters; the scaffolded library
    identity (barn/ dir, dist name, module name) is always lowercase.
    """

    @pytest.fixture
    def cased_project(self, tmp_path, monkeypatch, fake_home):
        monkeypatch.chdir(tmp_path)
        from haywire_studio.init import init_project

        init_project("My-Cool-Project", auto_sync=False)
        return tmp_path / "My-Cool-Project"

    def test_root_pyproject_name_keeps_case(self, cased_project):
        data = toml.loads((cased_project / "pyproject.toml").read_text())
        assert data["project"]["name"] == "My-Cool-Project"

    def test_barn_library_dir_is_lowercase(self, cased_project):
        assert (cased_project / "barn" / "hay-my-cool-project").is_dir()
        # Directory listing rather than .exists(): on a case-insensitive
        # filesystem (default macOS), .exists() on the wrong-cased path would
        # resolve to the same inode and pass regardless of actual casing.
        assert [p.name for p in (cased_project / "barn").iterdir()] == ["hay-my-cool-project"]


class TestSameNameAcrossProjectsAllowed:
    """Two unrelated projects may share the same library name: heaps are per project."""

    def test_second_init_with_same_name_succeeds(self, tmp_path, monkeypatch, fake_home):
        from haywire_studio.init import init_project

        a = tmp_path / "a"
        a.mkdir()
        monkeypatch.chdir(a)
        init_project("test-project", auto_sync=False)

        b = tmp_path / "b"
        b.mkdir()
        monkeypatch.chdir(b)
        init_project("test-project", auto_sync=False)

        # Each project derives its own heap.
        for parent in (a, b):
            names = [entry["name"] for entry in derive_heaps(parent / "test-project")]
            assert names == ["hay-test-project"]


class TestDevModeProjectRegistration:
    """A `haywire init --dev` project derives the dev repo's libraries as heaps."""

    @pytest.fixture
    def scaffold_dev_with_fake_home(self, tmp_path, monkeypatch, fake_home):
        monkeypatch.chdir(tmp_path)
        from haywire_studio.init import _get_dev_repo_root, init_project

        init_project("test-dev-project", auto_sync=False, dev_repo=_get_dev_repo_root())
        return tmp_path / "test-dev-project"

    def test_project_marketplace_has_all_dev_repo_libraries(self, scaffold_dev_with_fake_home):
        heaps = derive_heaps(scaffold_dev_with_fake_home)
        names = {entry["name"] for entry in heaps}

        # The scaffolded project library:
        assert "hay-test-dev-project" in names

        # The dev-repo libraries:
        for dev_lib in [
            "haybale-core",
            "haybale-studio",
            "haybale-graph-editor",
            "haybale-haystack",
            "haybale-example",
            "haybale-testing",
            "haybale-TEST_A",
        ]:
            assert dev_lib in names, f"missing dev-repo library: {dev_lib}"

    def test_dev_locals_paths_point_at_dev_repo(self, scaffold_dev_with_fake_home):
        from haywire_studio.init import _get_dev_repo_root

        heaps = derive_heaps(scaffold_dev_with_fake_home)
        dev_root = _get_dev_repo_root()

        for entry in heaps:
            if entry["name"] == "hay-test-dev-project":
                continue  # The project's own library lives in the project, not the dev repo
            path = entry["path"]
            assert Path(path).is_relative_to(Path(dev_root).resolve()), (
                f"{entry['name']}: {path} not under {dev_root}"
            )
            assert Path(path).is_dir(), f"{entry['name']}: {path} does not exist"

    def test_dev_mode_does_not_write_heaps_to_user_global(self, scaffold_dev_with_fake_home, fake_home):
        """--dev keeps the user-global marketplace's [[heaps]] empty."""
        data = toml.loads(
            (fake_home / ".haywire" / "db" / "haybale_marketplace" / "marketplace.toml").read_text()
        )
        assert data.get("heaps", []) == []

    def test_regular_init_does_not_register_dev_repo_libraries(self, scaffold_project_with_fake_home):
        """Without --dev, the project's own library is its only heap."""
        heaps = derive_heaps(scaffold_project_with_fake_home)
        names = [entry["name"] for entry in heaps]
        assert names == ["hay-test-project"]

    def test_dev_heaps_carry_decorator_dependencies(self, scaffold_dev_with_fake_home):
        """A dev heap carries the library's linked_libraries so the install gate can check.

        haybale-haystack's @library decorator declares haybale_studio +
        haybale_graph_editor; both must be written (pip-package form) into its
        derived heap's `linked_libraries` field.
        """
        heaps = derive_heaps(scaffold_dev_with_fake_home)
        haystack = next(e for e in heaps if e["name"] == "haybale-haystack")
        deps = set(haystack.get("linked_libraries", []))
        assert {"haybale-studio", "haybale-graph-editor"} <= deps
        # The decorator only declares haybale libraries — no framework/PyPI deps.
        assert all(d.startswith("haybale-") for d in deps)
