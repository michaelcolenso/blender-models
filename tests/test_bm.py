"""bm CLI, spec validation and release-asset restore (no bpy, no network)."""
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from bmodels import assets, checks, cli, project, spec
from bmodels.paths import BUILD, ROOT, TEMPLATES


class SpecTests(unittest.TestCase):
    def test_repo_and_template_specs_validate(self):
        paths = project.all_specs() + sorted((TEMPLATES / "project/specs").glob("*.yaml"))
        self.assertTrue(paths)
        for path in paths:
            with self.subTest(spec=path.name):
                self.assertEqual(spec.check(spec.load(path)), [])

    def test_unsourced_element_fails(self):
        s = {"sources": [], "elements": [{"id": "a", "size": [1, 1, 1], "at": [0, 0, 0], "trade": "t", "status": "confirmed"}]}
        self.assertTrue(any("source" in e for e in spec.check(s)))

    def _sample(self):
        return spec.load(ROOT / "projects/sample/specs/sample-bay.yaml")

    def _errors(self, mutate):
        s = self._sample()
        mutate(s)
        return spec.check(s)

    def test_misspelled_or_unknown_check_fails(self):
        self.assertTrue(any("checks[3]" in e for e in self._errors(lambda s: s["checks"].append({"cout": 3, "element": "joist"}))))
        self.assertTrue(any("unknown key" in e for e in self._errors(lambda s: s["checks"][0].update(tolerance=1))))

    def test_spec_without_checks_or_elements_fails(self):
        self.assertTrue(any(e.startswith("checks: required") for e in self._errors(lambda s: s.pop("checks"))))
        self.assertTrue(any(e.startswith("elements:") for e in self._errors(lambda s: s.update(elements=[]))))

    def test_malformed_geometry_and_type_fail(self):
        for bad in ("3x4x5", [1, 2], [1, 2, "3"]):
            with self.subTest(size=bad):
                self.assertTrue(any("three numbers" in e for e in self._errors(lambda s, bad=bad: s["elements"][0].update(size=bad))))
        self.assertTrue(any("unknown type" in e for e in self._errors(lambda s: s["elements"][0].update(type="hose"))))

    def test_duplicate_source_id_fails(self):
        self.assertTrue(any("duplicate id" in e for e in self._errors(lambda s: s["sources"].append(dict(s["sources"][0])))))

    def test_house_opening_status_is_validated(self):
        s = spec.load(ROOT / "projects/qp-cottage-a/specs/qp-cottage-a.yaml")
        house = next(e for e in s["elements"] if e.get("type") == "house")
        house["openings"][0].update(status="confirmd", source="nope")
        self.assertTrue(any("status must be one of" in e for e in spec.check(s)))

    def test_house_part_provenance_and_qto_are_validated(self):
        def errors(provenance=None, qto=None):
            s = spec.load(ROOT / "projects/qp-cottage-a/specs/qp-cottage-a.yaml")
            house = next(e for e in s["elements"] if e.get("type") == "house")
            if provenance is not None:
                house["provenance"] = provenance
            if qto is not None:
                house["qto"] = qto
            return spec.check(s)

        self.assertEqual(errors({"walls": {"status": "assumed", "basis": "not photographed"},
                                 "roof": {"status": "provisional", "source": "AH202"}}), [])
        bad = {
            "unknown part": ({"slab": {"status": "assumed", "basis": "x"}}, "unknown part"),
            "bad status": ({"roof": {"status": "documented"}}, "status must be one of"),
            "assumed without basis": ({"walls": {"status": "assumed"}}, "needs a 'basis'"),
            "unknown source": ({"foundation": {"status": "provisional", "source": "Z9"}}, "source id"),
        }
        for name, (prov, msg) in bad.items():
            with self.subTest(name):
                self.assertTrue(any(msg in e for e in errors(prov)), errors(prov))
        self.assertTrue(any("qto.wall_methd" in e for e in errors(qto={"wall_methd": "x"})))
        self.assertTrue(any("qto.nominal" in e for e in errors(qto={"nominal": ["A"]})))

    def test_palette_must_be_linear_rgb(self):
        self.assertEqual(self._errors(lambda s: s.update(palette={"siding": [0.6, 0.5, 0.33]})), [])
        for bad in ([1, 2, 3], [0.5, 0.5], "yellow"):
            with self.subTest(rgb=bad):
                self.assertTrue(any("palette.siding" in e for e in self._errors(lambda s, bad=bad: s.update(palette={"siding": bad}))))

    def test_assumed_needs_basis(self):
        s = {"sources": [], "elements": [{"id": "a", "size": [1, 1, 1], "at": [0, 0, 0], "trade": "t", "status": "assumed"}]}
        self.assertTrue(any("basis" in e for e in spec.check(s)))


class AssetTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.tmp = Path(self._tmpdir.name)
        self.downloads = self.tmp / "downloads"
        self.downloads.mkdir()
        (self.downloads / "film.mp4").write_bytes(b"film")
        with zipfile.ZipFile(self.downloads / "model.zip", "w") as z:
            z.writestr("pkg/model.blend", b"blend")
        records = []
        for name in ("film.mp4", "model.zip"):
            p = self.downloads / name
            records.append({"name": name, "bytes": p.stat().st_size, "sha256": assets.digest(p)})
        records[0]["dest"] = "out/film.mp4"
        records[1]["extract"] = {"pkg/model.blend": "models/model.blend"}
        self.manifest = self.tmp / "release-assets.json"
        self.manifest.write_text(json.dumps({"tag": "t", "assets": records}))

    def test_pull_restores_dest_and_extract(self):
        assets.pull(self.manifest, extra_dirs=[self.downloads])
        self.assertEqual((self.tmp / "out/film.mp4").read_bytes(), b"film")
        self.assertEqual((self.tmp / "models/model.blend").read_bytes(), b"blend")
        self.assertTrue(assets.verify(self.manifest, [self.downloads]))

    def test_pull_preserves_modified_target_and_writes_nothing(self):
        (self.tmp / "models").mkdir()
        (self.tmp / "models/model.blend").write_bytes(b"edited")
        with self.assertRaises(FileExistsError):
            assets.pull(self.manifest, extra_dirs=[self.downloads])
        self.assertFalse((self.tmp / "out/film.mp4").exists())  # all-or-nothing

    def test_corrupt_download_is_not_used(self):
        (self.downloads / "film.mp4").write_bytes(b"flim")
        self.assertFalse(assets.verify(self.manifest, [self.downloads]))

    def test_pull_blocks_path_traversal(self):
        bad_dest = self.tmp / "bad-dest.json"
        data = json.loads(self.manifest.read_text())
        data["assets"][0]["dest"] = "../escape.mp4"
        bad_dest.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            assets.pull(bad_dest, extra_dirs=[self.downloads])
        self.assertFalse((self.tmp.parent / "escape.mp4").exists())

        bad_extract = self.tmp / "bad-extract.json"
        data = json.loads(self.manifest.read_text())
        data["assets"][1]["extract"] = {"pkg/model.blend": "../escape.blend"}
        bad_extract.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            assets.pull(bad_extract, extra_dirs=[self.downloads])
        self.assertFalse((self.tmp.parent / "escape.blend").exists())


class NewSiteTests(unittest.TestCase):
    def test_new_site_from_template_validates(self):
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            old = cli.PROJECTS
            cli.PROJECTS = tmp
            try:
                for kind in ("element", "detail"):
                    self.assertEqual(cli.main(["new", f"demo-{kind}", "--type", kind, "--name", "Demo"]), 0)
                    site = tmp / f"demo-{kind}"
                    self.assertIn('name: "Demo"', (site / "project.yaml").read_text())
                    self.assertTrue((site / "products/.gitkeep").exists())
                    s = spec.load(site / "specs" / f"demo-{kind}-{kind}.yaml")
                    self.assertEqual(spec.kind(s), kind)
                    self.assertEqual(spec.check(s), [])
                    self.assertNotIn("{{", (site / "README.md").read_text())
            finally:
                cli.PROJECTS = old

    def test_large_new_file_is_blocked(self):
        BUILD.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=BUILD) as tmp_str:
            big = Path(tmp_str) / "render.mp4"
            big.write_bytes(b"0" * (2 * 1024 * 1024))
            small = big.with_name("poster.png")
            small.write_bytes(b"0" * 1024)
            rel = lambda p: str(p.relative_to(ROOT))
            errors = checks.large_files([rel(big), rel(small)])
            self.assertEqual(len(errors), 1)
            self.assertIn("bm publish", errors[0])

    def test_inventory_lists_every_site_with_steps_and_deliverables(self):
        inv = {s["site"]: s for s in cli.inventory()}
        self.assertEqual(set(inv), {s.name for s in project.sites()})
        for s in inv.values():
            for p in s["products"]:
                self.assertTrue("check" in p["steps"] or p["check_unavailable"],
                                f"{p['ref']} needs a `check` step for CI or check_unavailable")
                for d in p["deliverables"]:
                    self.assertTrue((ROOT / d).is_dir(), f"{p['ref']}: deliverables {d} does not exist")
            for sp in s["specs"]:
                self.assertTrue(sp["build_dir"].startswith(f"build/{s['site']}/"))

    def test_doctor_reports_every_check_with_a_fix(self):
        from bmodels import doctor
        for name, ok, detail, fix, blocks in doctor.checks():
            self.assertIsInstance(ok, bool, name)
            self.assertTrue(fix and blocks, name)

    def test_doctor_maps_missing_chromium_libs_to_packages(self):
        from bmodels import doctor
        ldd = ("\tlibnspr4.so => not found\n\tlibnss3.so => not found\n\tlibnssutil3.so => not found\n"
               "\tlibasound.so.2 => not found\n\tlibc.so.6 => /lib/x86_64-linux-gnu/libc.so.6 (0x7f)\n")
        libs = doctor.missing_libs(ldd)
        self.assertEqual(libs, ["libasound.so.2", "libnspr4.so", "libnss3.so", "libnssutil3.so"])
        self.assertEqual(doctor.chromium_fix(libs[1:]), "sudo apt-get install -y libnspr4 libnss3")
        self.assertIn("playwright install-deps chromium", doctor.chromium_fix(libs))
        self.assertNotIn("libasound2t64", doctor.chromium_fix(libs))
        self.assertIn("install-deps", doctor.chromium_fix(["libgbm.so.1"]))
        self.assertEqual(doctor.missing_libs("\tlibc.so.6 => /lib/libc.so.6 (0x7f)\n"), [])
        self.assertEqual(doctor.missing_libs("ldd: command not found\n"), [])

    def test_doctor_honours_chromium_path_override(self):
        from bmodels import doctor
        with patch.dict(os.environ, {"CHROMIUM_PATH": "custom/chromium"}):
            self.assertEqual(doctor.playwright_chromium(), ROOT / "custom/chromium")

    def test_doctor_finds_browser_in_configured_cache(self):
        from bmodels import doctor
        with tempfile.TemporaryDirectory() as tmp:
            core = Path(tmp) / doctor.PLAYWRIGHT_PRODUCT / "node_modules/playwright-core"
            core.mkdir(parents=True)
            (core / "browsers.json").write_text(json.dumps({"browsers": [
                {"name": "chromium", "revision": "1000"},
                {"name": "chromium-headless-shell", "revision": "999"},
            ]}))
            shared = Path(tmp) / "ms-playwright"
            for cache, env in (
                (shared, {"XDG_CACHE_HOME": tmp}),
                (shared, {"PLAYWRIGHT_BROWSERS_PATH": str(shared)}),
                (shared, {"PLAYWRIGHT_BROWSERS_PATH": "ms-playwright", "INIT_CWD": tmp}),
                (core / ".local-browsers", {"PLAYWRIGHT_BROWSERS_PATH": "0"}),
            ):
                for revision in (999, 1000):
                    binary = cache / f"chromium_headless_shell-{revision}/chrome-headless-shell-linux64/chrome-headless-shell"
                    binary.parent.mkdir(parents=True, exist_ok=True)
                    binary.touch()
                expected = cache / "chromium_headless_shell-999/chrome-headless-shell-linux64/chrome-headless-shell"
                with self.subTest(env=env), patch.dict(os.environ, env, clear=True), \
                        patch.object(doctor, "ROOT", Path(tmp)):
                    self.assertEqual(doctor.playwright_chromium(), expected)

    def test_doctor_does_not_substitute_an_unrelated_browser_revision(self):
        from bmodels import doctor
        with tempfile.TemporaryDirectory() as tmp:
            core = Path(tmp) / doctor.PLAYWRIGHT_PRODUCT / "node_modules/playwright-core"
            core.mkdir(parents=True)
            metadata = core / "browsers.json"
            binary = Path(tmp) / "chromium_headless_shell-1000/chrome-headless-shell-linux64/chrome-headless-shell"
            binary.parent.mkdir(parents=True)
            binary.touch()
            records = (None, "invalid JSON", '{"browsers": []}', json.dumps({"browsers": [
                {"name": "chromium-headless-shell", "revision": "999"},
            ]}))
            for record in records:
                if record is not None:
                    metadata.write_text(record)
                with self.subTest(metadata=record), patch.object(doctor, "ROOT", Path(tmp)), \
                        patch.dict(os.environ, {"PLAYWRIGHT_BROWSERS_PATH": tmp}, clear=True):
                    self.assertIsNone(doctor.playwright_chromium())

    def test_doctor_reports_chromium_library_failures_with_matching_fixes(self):
        from bmodels import doctor
        cases = [
            (None, True, (0, ""), False, "no Playwright Chromium", "playwright install chromium"),
            (Path("/browser/chromium"), False, (0, ""), False, "ldd", "libc-bin"),
            (Path("/browser/chromium"), True, (0, "libnss3.so => not found"), False, "libnss3.so", "libnss3"),
            (Path("/browser/chromium"), True, (1, "libnss3.so => not found"), False, "libnss3.so", "libnss3"),
            (Path("/browser/chromium"), True, (1, "ldd: not a dynamic executable"), False,
             "not a dynamic executable", "playwright install chromium"),
            (Path("/browser/chromium"), True, (0, "libc.so.6 => /lib/libc.so.6"), True,
             "libraries resolved", "playwright install chromium"),
        ]
        for binary, ldd, result, ok, detail, fix in cases:
            with self.subTest(binary=binary, ldd=ldd, result=result), \
                    patch.object(doctor.sys, "platform", "linux"), \
                    patch.object(doctor, "playwright_chromium", return_value=binary), \
                    patch.object(doctor.shutil, "which", return_value="ldd" if ldd else None), \
                    patch.object(doctor, "_run", return_value=result):
                name, actual_ok, actual_detail, actual_fix, blocks = doctor.chromium_check()
                self.assertEqual(name, "Playwright Chromium libraries")
                self.assertEqual(actual_ok, ok)
                self.assertIn(detail, actual_detail)
                self.assertIn(fix, actual_fix)
                self.assertTrue(blocks)

    def test_doctor_skips_linux_library_check_on_other_platforms(self):
        from bmodels import doctor
        with patch.object(doctor.sys, "platform", "darwin"), patch.object(doctor, "_run") as run:
            _, ok, detail, fix, blocks = doctor.chromium_check()
            self.assertTrue(ok)
            self.assertIn("skipped", detail)
            self.assertTrue(fix and blocks)
            run.assert_not_called()

    def test_add_product_scaffolds_a_runnable_check(self):
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            old = (project.PROJECTS, cli.PROJECTS)
            project.PROJECTS = cli.PROJECTS = tmp
            try:
                cli.main(["new", "demo"])
                self.assertEqual(cli.main(["add-product", "demo/film", "--kind", "film"]), 0)
                p = project.product("demo/film")
                self.assertEqual(p.meta["kind"], "film")
                self.assertTrue(p.deliverables.is_dir())
                self.assertEqual(cli.main(["run", "demo/film", "check"]), 0)
            finally:
                project.PROJECTS, cli.PROJECTS = old

    def test_invalid_site_or_product_slug_fails(self):
        with self.assertRaises(SystemExit):
            cli.main(["new", "../evil"])
        with self.assertRaises(SystemExit):
            cli.main(["add-product", "sample/Bad_Name"])

    def test_repo_cie_states_validate(self):
        self.assertEqual(checks.cie_states(), [])

    def test_changed_products_include_dependents(self):
        site = project.Site("demo", ROOT / "projects/demo")
        def prod(name, **meta):
            return project.Product(site, name, site.dir / "products" / name, meta)
        water, repipe, film = prod("water"), prod("repipe", depends_on=["demo/water"]), prod("film", depends_on=["demo/repipe"])
        other = prod("other")
        products = [water, repipe, film, other]
        refs = lambda files: [p.ref for p in project.affected_products(products, files)]
        self.assertEqual(refs(["projects/demo/products/water/spec.json"]), ["demo/water", "demo/repipe", "demo/film"])
        self.assertEqual(refs(["projects/demo/deliverables/water/takeoff.json"]), ["demo/water", "demo/repipe", "demo/film"])
        self.assertEqual(refs(["projects/demo/products/repipe/app.js"]), ["demo/repipe", "demo/film"])
        self.assertEqual(refs(["projects/demo/products/other/x.py", "README.md"]), ["demo/other"])
        self.assertEqual(refs(["projects/demo/products/waterworks/x.py"]), [])

    def test_repo_product_dependencies_resolve(self):
        self.assertEqual([e for e in checks.metadata() if "depends_on" in e], [])
        self.assertIn("highland/water", project.product("highland/repipe").meta.get("depends_on", []))

    def test_paths_point_at_repo(self):
        self.assertTrue((ROOT / "pyproject.toml").exists())

    def test_run_tool_preserves_caller_cwd(self):
        with patch.object(cli.subprocess, "run") as mock_run:
            mock_run.return_value.returncode = 0
            self.assertEqual(cli.run_tool("calibrate", ["foo.pdf"]), 0)
        self.assertEqual(mock_run.call_args.args[0], [cli.sys.executable, "-m", "bmodels.calibrate", "foo.pdf"])
        self.assertNotIn("cwd", mock_run.call_args.kwargs)

    def test_cmd_build_resolves_relative_spec_path(self):
        import argparse
        rel_spec = Path("specs/sample-bay.yaml")
        old_cwd = Path.cwd()
        os.chdir(ROOT / "projects/sample")
        try:
            with patch.object(cli.subprocess, "run") as mock_run:
                mock_run.return_value.returncode = 0
                rc = cli.cmd_build(argparse.Namespace(
                    targets=[str(rel_spec)],
                    changed=None,
                    realistic=False,
                    no_render=True,
                ))
        finally:
            os.chdir(old_cwd)
        self.assertEqual(rc, 0)
        cmd_args = mock_run.call_args.args[0]
        self.assertEqual(cmd_args[3], str((ROOT / "projects/sample/specs/sample-bay.yaml").resolve()))
        self.assertEqual(mock_run.call_args.kwargs["cwd"], ROOT)


FAKE_GH = """#!/bin/sh
echo "$@" >> "$GH_LOG"
case "$1 $2" in
  "release view") exit 1 ;;
  "repo view") echo owner/repo ;;
esac
"""


class PublishTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.tmp = Path(self._tmpdir.name)
        bin_ = self.tmp / "bin"
        bin_.mkdir()
        (bin_ / "gh").write_text(FAKE_GH)
        (bin_ / "gh").chmod(0o755)
        self.log = self.tmp / "gh.log"
        self.env = {"PATH": f"{bin_}:{os.environ['PATH']}", "GH_LOG": str(self.log)}
        self.old_env = {k: os.environ.get(k) for k in self.env}
        os.environ.update(self.env)

    def tearDown(self):
        for k, v in self.old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_publish_creates_manifest_release_and_records_checksums(self):
        site = self.tmp / "projects/demo"
        (site / "products/film").mkdir(parents=True)
        (site / "project.yaml").write_text("name: Demo\nrelease_tag_prefix: demo\n")
        (site / "products/film/product.yaml").write_text("kind: film\nsteps: {render: echo}\n")
        movie = self.tmp / "film.mp4"
        movie.write_bytes(b"x" * 10)
        old = project.PROJECTS
        project.PROJECTS = self.tmp / "projects"
        try:
            self.assertEqual(cli.main(["publish", "demo/film", str(movie), "--tag", "demo-film-test"]), 0)
        finally:
            project.PROJECTS = old
        m = json.loads((site / "products/film/release-assets.json").read_text())
        self.assertEqual((m["repository"], m["tag"], m["storage"]), ("owner/repo", "demo-film-test", "release"))
        self.assertEqual(m["assets"], [{"name": "film.mp4", "bytes": 10, "sha256": assets.digest(movie)}])
        calls = self.log.read_text().splitlines()
        self.assertTrue(any(c.startswith("release create demo-film-test") for c in calls))
        self.assertTrue(any(c.startswith("release upload demo-film-test") and c.endswith("film.mp4") for c in calls))

    def test_publish_refuses_lfs_manifest(self):
        site = self.tmp / "projects/demo"
        (site / "products/old").mkdir(parents=True)
        (site / "project.yaml").write_text("name: Demo\n")
        (site / "products/old/product.yaml").write_text("kind: film\nsteps: {render: echo}\n")
        (site / "products/old/release-assets.json").write_text('{"tag": "t", "storage": "git-lfs", "assets": []}')
        old = project.PROJECTS
        project.PROJECTS = self.tmp / "projects"
        try:
            with self.assertRaises(SystemExit):
                cli.main(["publish", "demo/old", str(self.tmp / "x.mp4")])
        finally:
            project.PROJECTS = old


class LintCheckTests(unittest.TestCase):
    def test_lint_passes_on_src_and_tests(self):
        self.assertEqual(checks.lint(), [])

    def test_lint_reports_violation(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.py"
            bad.write_text("import os\n")
            errors = checks.lint((str(bad),))
            self.assertTrue(any("F401" in e for e in errors), errors)


if __name__ == "__main__":
    unittest.main()
