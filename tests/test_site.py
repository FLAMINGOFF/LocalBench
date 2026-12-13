"""Static snapshot tests using isolated fixtures. No real issues are fetched."""

import base64
import hashlib
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from localbench import community
from scripts import build_site
from tests.test_community import fixture, issue


class SiteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.out = self.home / "site"
        self.path = self.home / "entry.json"

    def issues(self):
        rows = []
        for i, speed in enumerate((42, 48, 55, 43)):
            report = fixture(speed)
            report["device"]["chip"] = "Apple M3 Pro" if not i else "Apple M4 Max"
            fields = issue(community.export(report, self.path))
            rows.append(
                fields | {"number": 31 + i, "created_at": f"2026-01-0{i + 1}T01:00:00Z"}
            )
        return rows

    def synced(self):
        issues = self.issues()
        issues.append(
            issues[0] | {"number": 999, "body": "</script><img src=private-data>"}
        )
        with patch.object(community, "_page", return_value=issues):
            return build_site.build(self.out, sync=True)

    @patch.object(community, "_page", side_effect=AssertionError("unexpected network"))
    def test_default_ignores_home_and_local_source_is_explicit(self, _):
        raw = community.export(fixture(), self.path)["entry"]
        community.board(self.home, source=self.path)
        with patch.dict(os.environ, LOCALBENCH_HOME=str(self.home)):
            self.assertEqual(build_site.build(self.out)["entries"], [])
        modified = raw | {"generation_tps": 999}
        self.path.write_text(json.dumps([raw, modified]))
        preview = build_site.build(self.out, source=self.path)
        self.assertEqual(preview["source"], "preview")
        self.assertEqual(len(preview["entries"]), 1)
        with self.assertRaises(ValueError):
            build_site.build(self.out, sync=True, source=self.path)

    def test_sync_preserves_verifier_and_snapshot(self):
        data = self.synced()
        self.assertEqual(data["stats"]["entries"], 4)
        self.assertEqual([e["rank"] for e in data["entries"]], [1, 2, 3, 4])
        self.assertEqual(data["stats"]["cohorts"][0]["median_generation_tps"], 45.5)
        for name, value in (
            ("scores", data),
            ("stats", data["stats"]),
            ("profiles", data["profiles"]),
        ):
            raw = (self.out / "api" / "v1" / f"{name}.json").read_text()
            self.assertEqual(json.loads(raw), value)
            self.assertNotIn("private-", raw)
        page = (self.out / "index.html").read_text()
        self.assertNotIn("private-", page)
        code = re.search(r"<script>(.*?)</script>", page, re.DOTALL)[1]
        self.assertIn(
            "sha256-"
            + base64.b64encode(hashlib.sha256(code.encode()).digest()).decode(),
            page,
        )
        self.assertNotIn("<script src=", page)

    @unittest.skipUnless(os.getenv("LOCALBENCH_CHROMIUM"), "optional headless Chromium")
    def test_interactions_and_explicit_refresh(self):
        from playwright.sync_api import sync_playwright

        data = self.synced()
        api = (self.out / "api" / "v1" / "scores.json").read_text()
        build_site.build(self.out)
        page = (self.out / "index.html").read_text()
        with sync_playwright() as driver:
            browser = driver.chromium.launch(
                executable_path=os.environ["LOCALBENCH_CHROMIUM"]
            )
            tab = browser.new_page(locale="en-US")
            errors = []
            tab.on("pageerror", lambda err: errors.append(str(err)))
            seen = []

            def respond(route):
                seen.append(route.request.url)
                route.fulfill(
                    body=api if len(seen) == 1 else '{"invalid":true}',
                    headers={"access-control-allow-origin": "*"},
                    content_type="application/json",
                )

            tab.route("**/*", respond)
            tab.set_content(page)
            self.assertFalse(seen)
            tab.locator("#refresh").click()
            tab.locator("#refresh:enabled").wait_for(timeout=3000)
            self.assertEqual(len(seen), 1)
            self.assertIn("/board-data/api/v1/scores.json", seen[0])
            self.assertEqual(tab.locator("#results tbody tr").count(), 4)
            self.assertEqual(tab.locator(".trend circle").count(), 3)
            self.assertEqual(tab.locator(".deviceScore").count(), 2)
            tab.locator("[data-catalog=models]").click()
            self.assertEqual(tab.locator("#catalog tbody tr").count(), 1)
            for width in (1420, 390):
                tab.set_viewport_size({"width": width, "height": 940})
                self.assertTrue(
                    tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
                )
            tab.locator("#refresh").click()
            tab.locator("#refresh:enabled").wait_for(timeout=3000)
            self.assertEqual(tab.locator("#results tbody tr").count(), 4)
            tab.locator("#language").click()
            tab.locator("[data-filter=chip]").select_option("Apple M3 Pro")
            self.assertEqual(tab.locator("#results tbody tr").count(), 1)
            tab.locator("#results .textLink").click()
            tab.locator("dialog").wait_for()
            self.assertEqual(tab.locator("[data-badge]").count(), 1)
            self.assertEqual(tab.locator("[data-social]").count(), 1)
            self.assertIn("#result=", tab.url)
            tab.locator("[data-action=close]").click()
            with tab.expect_download() as dl:
                tab.locator("#saveHTML").click()
            saved = dl.value.path().read_text()
            self.assertIn(data["entries"][0]["id"], saved)
            another = browser.new_page()
            another.set_content(saved)
            self.assertEqual(another.locator("#results tbody tr").count(), 4)
            self.assertFalse(errors)
            browser.close()

    def test_versioned_pages_badges_filters_and_loopback_server(self):
        import http.client
        from threading import Thread

        from localbench import community_api

        with patch.object(community_api, "PAGE_SIZE", 2):
            data = self.synced()
        root = self.out / "api" / "v2"

        def read(name):
            return json.loads((root / name).read_text())

        self.assertEqual(read("index.json")["pages"], 2)
        self.assertEqual(read("pages/1.json")["next"], "2.json")
        self.assertEqual(read("pages/2.json")["previous"], "1.json")
        key = data["entries"][0]["id"]
        self.assertEqual(len(read(read("filters.json")["backend"]["mlx"])["scores"]), 4)
        self.assertEqual(len(read("hardware.json")), 2)
        self.assertEqual(read("models.json")[0]["license"], None)
        self.assertEqual(len(next(iter(read("comparisons.json").values()))), 2)
        self.assertIn("token/s", (root / f"badges/{key}.svg").read_text())
        self.assertIn("#result=" + key, read(f"scores/{key}.json")["url"])
        with community_api.server(self.out, 0) as httpd:
            worker = Thread(target=httpd.serve_forever, daemon=True)
            worker.start()
            try:
                conn = http.client.HTTPConnection(*httpd.server_address, timeout=3)

                def get(path, **headers):
                    conn.request("GET", path, headers=headers)
                    reply = conn.getresponse()
                    return reply.status, reply.read(), reply.getheader("ETag")

                status, body, etag = get("/api/v2/scores?chip=Apple+M4+Max&per_page=2")
                self.assertEqual(status, 200)
                page = json.loads(body)
                self.assertEqual((page["total"], len(page["entries"])), (3, 2))
                self.assertEqual(len(json.loads(get(page["next"])[1])["entries"]), 1)
                self.assertEqual(
                    get(
                        "/api/v2/scores?chip=Apple+M4+Max&per_page=2",
                        **{"If-None-Match": etag},
                    )[0],
                    304,
                )
                self.assertEqual(get("/api/v2/scores?page=0")[0], 400)
                self.assertEqual(get("/api/v2/scores?unknown=x")[0], 400)
                self.assertEqual(get("/index.html")[0], 404)
                self.assertEqual(
                    get("/api/v2/index.json", Host="external.invalid")[0], 400
                )
                conn.close()
            finally:
                httpd.shutdown()
                worker.join()
        build_site.build(self.out)
        self.assertFalse((root / f"badges/{key}.svg").exists())
        self.assertFalse((root / "pages/2.json").exists())
        self.assertFalse((root / f"scores/{key}.json").exists())

    def test_catalog_license_is_bound_to_digest_and_public_evidence(self):
        registry = self.home / "registry.json"
        record = community.export(fixture(), self.path)["entry"]
        meta = {
            "digest": record["model_digest"],
            "version": "1.2.1",
            "license": "Apache-2.0",
            "issue": 124,
        }
        registry.write_text(json.dumps({"v": 1, "models": [meta], "reviews": []}))
        data = build_site.build(self.out, source=self.path, registry=registry)
        self.assertEqual(data["catalog"]["models"][0]["license"], "Apache-2.0")
        registry.write_text(
            json.dumps({"v": 1, "models": [meta | {"issue": None}], "reviews": []})
        )
        with self.assertRaises(ValueError):
            build_site.build(self.out, source=self.path, registry=registry)

    def test_configuration_pages_history_and_controlled_medians(self):
        from localbench import community_api
        data = self.synced()
        root = self.out / "api" / "v2"
        hardware = data["catalog"]["hardware"]
        key = community_api.device_id(data["entries"][0])
        self.assertEqual(hardware[1]["device_id"], key)
        detail = json.loads((root / f"devices/{key}.json").read_text())
        self.assertEqual(detail["device"]["count"], 3)
        history = detail["history"][data["entries"][0]["cohort"]]
        self.assertEqual([r["generation_tps"] for r in history], [48,55,43])
        self.assertIn(key, (self.out / "sitemap.xml").read_text())
        self.assertTrue((self.out / f"devices/{key}.html").is_file())
        self.assertIn("Apple M4 Max", (self.out / "devices/index.html").read_text())
        ranked = data["catalog"]["rankings"]
        self.assertEqual(len(ranked["model"]), 2)  # never compare different Macs
        (chips,) = ranked["chip"].values()
        self.assertEqual([r["median_generation_tps"] for r in chips], [48,42])
        first = community.measurement(fixture(50), 0)
        variant = fixture(60)
        variant["rows"][0].update(model="qwen3-32b-8bit")
        variant["rows"][0]["identity"].update(bits=8, digest="f"*64)
        second = community.measurement(variant, 0)
        rows = community._rank({"local": [first,second], "github": []})
        reviews = {first["id"]: [{"action": "reproduced"}]}
        ranks = community_api.catalog(rows, {}, reviews)["rankings"]
        (quants,) = ranks["quantization"].values()
        self.assertEqual([r["rank"] for r in quants], [1,2])
        self.assertEqual([r["reviewed"] for r in quants], [0,1])
        build_site.build(self.out)
        self.assertFalse((self.out / f"devices/{key}.html").exists())
        self.assertFalse((root / f"devices/{key}.json").exists())

    @unittest.skipUnless(os.getenv("LOCALBENCH_CHROMIUM"), "optional headless Chromium")
    def test_private_verification_and_submission(self):
        from playwright.sync_api import sync_playwright
        from localbench import certificate
        data = self.synced()
        payload = certificate._text({"schema":1, "source":"local", "synthetic":False,
            "hardware":{"protocol":{"id":"LocalBench-Hardware-1"}, "status":"completed",
            "overall":84}, "score":84, "chip":"Apple M4 Pro"})
        receipt = {"schema":certificate.SCHEMA, "payload":payload, "id":certificate._sha(payload)}
        file = self.home / "receipt.json"
        file.write_text(certificate._text(receipt))
        with sync_playwright() as driver:
            browser = driver.chromium.launch(executable_path=os.environ["LOCALBENCH_CHROMIUM"])
            tab = browser.new_page(locale="en-US")
            errors, network = [], []
            tab.on("pageerror", lambda err: errors.append(str(err)))
            tab.route("https://**", lambda route: (network.append(route.request.url),route.abort()))
            tab.route("https://localhost/", lambda route: route.fulfill(
                body=(self.out / "index.html").read_text(), content_type="text/html; charset=utf-8"))
            tab.goto("https://localhost/#verify="+receipt["id"])
            tab.locator("#certificate").set_input_files(file)
            tab.get_by_text("File hash matches the link", exact=False).wait_for(timeout=3000)
            file = self.home / "tampered.json"
            file.write_text(certificate._text(receipt).replace("M4","M5"))
            tab.locator("#certificate").set_input_files(file)
            tab.get_by_text("Could not verify.",exact=False).wait_for(timeout=3000)
            tab.locator("[data-axis=quantization]").click()
            self.assertEqual(tab.locator(".leader").count(),1)
            tab.locator("[data-axis=chip]").click()
            self.assertEqual(tab.locator(".leader").count(),2)
            tab.locator(".leader a").first.click()
            tab.locator(".deviceHeader").wait_for(timeout=3000)
            self.assertEqual(tab.locator("#results tbody tr").count(),3)
            self.assertIn("#device=", tab.url)
            a, b = data["entries"][0],data["entries"][-1]
            tab.evaluate("location.hash=" + json.dumps("#compare="+a["id"]+"."+b["id"]))
            tab.wait_for_function("document.getElementById('right').value===window.location.hash.split('.')[1]")
            tab.locator("[data-action=swap]").click()
            self.assertEqual(tab.locator("#left").input_value(), b["id"])
            tab.locator("#scoreFile").set_input_files(self.path)
            tab.get_by_text("Result or measurement evidence already",exact=False).wait_for(timeout=3000)
            self.path = self.home / "new.json"
            exported = community.export(fixture(74), self.path)
            tab.locator("#scoreFile").set_input_files(self.path)
            tab.locator("#preview").wait_for(timeout=3000)
            self.assertTrue(tab.locator("#draft").is_disabled())
            tab.locator("#consent").check()
            tab.evaluate("window.open=(url)=>{window.submission=url}")
            tab.locator("#draft").click()
            self.assertEqual(issue({"url":tab.evaluate("window.submission")}), issue(exported))
            self.assertTrue(tab.locator("#draft").is_disabled())
            self.path = self.home / "unsafe.json"
            self.path.write_text(json.dumps(exported["entry"] | {"username":"private"}))
            tab.locator("#scoreFile").set_input_files(self.path)
            tab.get_by_text("Choose an unmodified", exact=False).wait_for(timeout=3000)
            self.assertTrue(tab.locator("#preview").is_hidden())
            self.assertFalse(errors)
            self.assertFalse(network)
            browser.close()
