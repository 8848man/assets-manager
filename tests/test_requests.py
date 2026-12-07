"""폴더 → 노드 AI 요청 테스트 (v3.1): 준비, 패키지(시트·묶음), 결과 수신, 미리보기, 선택 적용."""
import io
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))
from engine import Library  # noqa: E402
import folder_requests as freq  # noqa: E402
from test_engine import image_ref, rule, write  # noqa: E402
from PIL import Image  # noqa: E402


class RequestTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.drop = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.root, "image"))
        image_ref(self.root, "ill")
        rule(self.root, "sets/blog.md", "blog", None, "  image_style: ref:ill\n  tone: 친근\n")
        rule(self.root, "sets/child.md", "child", ["blog"], "  length: 짧게\n")
        # 놓을 폴더: 새 이미지 2개, 이미 있는 이미지 1개(ill.png와 같은 내용), css 1개
        d = os.path.join(self.drop, "dev")
        os.makedirs(os.path.join(d, "sub"))
        Image.new("RGB", (20, 20), (10, 120, 200)).save(os.path.join(d, "a.png"))
        Image.new("RGB", (20, 20), (200, 30, 90)).save(os.path.join(d, "sub", "b.png"))
        shutil.copy(os.path.join(self.root, "image", "ill.png"), os.path.join(d, "same.png"))
        write(d, "style.css", ":root{--accent:#2E6F5E} .card{border-radius:12px}")
        write(d, "notes.docx", "x")  # 지원하지 않는 형식
        self.folder = d

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)
        shutil.rmtree(self.drop, ignore_errors=True)

    def lib(self):
        return Library(self.root)

    def prepared(self, node="blog"):
        return freq.prepare(self.lib(), node, [self.folder])

    def test_prepare_marks_existing_and_skips_unsupported(self):
        req = self.prepared()
        names = {f["name"]: f for f in req["files"]}
        self.assertEqual(set(names), {"a.png", "b.png", "same.png", "style.css"})
        self.assertEqual(names["same.png"]["existing"], "ill")
        self.assertIsNone(names["a.png"]["existing"])
        self.assertIn("dev/notes.docx", req["skipped"])
        self.assertEqual(req["node_kind"], "set")
        self.assertIn("세트에 연결", req["recommended"])
        self.assertNotIn(req["id"], " ".join(self.lib().nodes))  # inbox는 노드가 아님

    def test_package_agent_and_chat_with_merge(self):
        req = self.prepared()
        a = freq.package(self.lib(), req["id"], "codex")
        self.assertEqual(len(a["files"]), 1)
        self.assertIn(os.path.join(self.root, "inbox", req["id"], "out"), a["prompt"])
        self.assertIn("이미 `ill` 노드로 등록됨", a["prompt"])
        self.assertIn("plan.yaml", a["prompt"])
        import yaml
        tp = os.path.join(self.root, "_defaults", "targets.yaml")
        with open(tp, encoding="utf-8") as f:
            t = yaml.safe_load(f)
        t["targets"]["chatgpt_web"]["max_files"] = 4  # 원본 3개 > 남은 자리 2개 → 합치기
        with open(tp, "w", encoding="utf-8") as f:
            yaml.safe_dump(t, f, allow_unicode=True)
        c = freq.package(self.lib(), req["id"], "chatgpt_web")
        self.assertEqual(set(c["merged"]), {"contact-sheet.png", "bundle.txt"})
        self.assertEqual(c["merged"]["contact-sheet.png"], ["a.png", "b.png"])
        self.assertTrue(all(os.path.exists(f) for f in c["files"]))
        self.assertIn("assets-import.zip", c["prompt"])

    def _result_zip(self, rid, plan, files):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("assets-import/plan.yaml", plan.replace("RID", rid))
            for k, v in files.items():
                z.writestr("assets-import/" + k, v)
        return buf.getvalue()

    def test_full_flow_preview_and_apply(self):
        req = self.prepared()
        freq.package(self.lib(), req["id"], "chatgpt_web")
        plan = """request: RID
summary: 개발 레퍼런스 등록
create:
  - { path: image/a.meta.yaml, reason: 새 아이콘 스타일 }
  - { path: image/dupe.meta.yaml, reason: 실수로 중복 }
  - { path: web/style.meta.yaml, reason: 토큰 }
update:
  - node: blog
    set_rules: { css_style: "ref:dev-tokens", image_style: "ref:dev-icon" }
    reason: 세트에 연결
relations:
  - { from: dev-icon, type: similar_to, to: ill, reason: 비슷함 }
"""
        files = {
            "image/a.meta.yaml": "id: dev-icon\ntype: image\ntitle: 아이콘\nfile: a.png\nsummary: 파란 아이콘\n",
            "image/dupe.meta.yaml": "id: dev-dupe\ntype: image\ntitle: 중복\nfile: same.png\n",
            "web/style.meta.yaml": "id: dev-tokens\ntype: web\ntitle: 토큰\nfile: style.css\n",
        }
        rid = freq.receive_zip(self.lib(), self._result_zip(req["id"], plan, files))
        self.assertEqual(rid, req["id"])
        pv = freq.preview(self.lib(), rid)
        it = {i["id"]: i for i in pv["items"]}
        self.assertTrue(it["c0"]["checked"])
        self.assertEqual(it["c1"]["duplicate_of"], "ill")
        self.assertFalse(it["c1"]["checked"])
        add = next(i for i in pv["items"] if i.get("key") == "css_style")
        ow = next(i for i in pv["items"] if i.get("key") == "image_style")
        self.assertEqual((add["kind"], add["checked"]), ("add", True))
        self.assertEqual((ow["kind"], ow["checked"]), ("overwrite", False))
        self.assertEqual(ow["before"], "ref:ill")
        self.assertEqual(ow["impact"], ["blog", "child"])
        self.assertEqual(add["depends_on"], ["c2"])
        # 기본 선택으로 적용하되 c2(토큰 생성)를 빼면 css_style 추가도 함께 빠져야 함
        sel = [i["id"] for i in pv["items"] if i["checked"] and i["id"] != "c2"]
        res = freq.apply(self.lib(), rid, sel)
        L = self.lib()
        self.assertIn("dev-icon", L.nodes)
        self.assertTrue(os.path.exists(os.path.join(self.root, "image", "a.png")))
        self.assertEqual(L.nodes["dev-icon"]["authored_by"], "chatgpt_web")
        self.assertNotIn("dev-tokens", L.nodes)
        self.assertNotIn("css_style", L.nodes["blog"]["rules"])
        self.assertEqual(L.nodes["blog"]["rules"]["image_style"]["value"], "ref:ill")  # 덮어쓰기 꺼짐 → 그대로
        self.assertIn({"type": "similar_to", "target": "ill"}, L.nodes["dev-icon"]["relations"])
        self.assertIn(add["id"], res["skipped"])
        self.assertEqual(L.nodes["blog"]["rules"]["tone"]["value"], "친근")  # 나머지 규칙 보존

    def test_overwrite_when_checked_and_agent_out_detection(self):
        req = self.prepared()
        freq.package(self.lib(), req["id"], "codex")
        out = os.path.join(self.root, "inbox", req["id"], "out")
        write(out, "plan.yaml", f"request: {req['id']}\nupdate:\n  - node: blog\n    set_rules: {{ tone: 단호 }}\n")
        self.assertEqual(freq.list_requests(self.root)[0]["status"], "received")
        pv = freq.preview(self.lib(), req["id"])
        ow = pv["items"][0]
        self.assertEqual(ow["kind"], "overwrite")
        freq.apply(self.lib(), req["id"], [ow["id"]])
        self.assertEqual(self.lib().nodes["blog"]["rules"]["tone"]["value"], "단호")

    def _result_dir(self, plan, files):
        d = os.path.join(self.drop, "result")
        write(d, "plan.yaml", plan)
        for rel, text in files.items():
            write(d, rel, text)
        return d

    def test_am_request_reaches_received_and_previews(self):
        """리뷰 12-07 R1-A: 한 명령으로 만들기 → 원본 → out/ → received → 미리보기 → 결과 한 줄."""
        import console
        d = self._result_dir("summary: 등록\ncreate:\n  - { path: image/a.meta.yaml, reason: 새 아이콘 }\n",
                             {"image/a.meta.yaml": "id: dev-icon\ntype: image\ntitle: 아이콘\nfile: a.png\n"})
        Image.new("RGB", (20, 20), (1, 2, 3)).save(os.path.join(d, "a.png"))  # 결과 폴더에 섞인 원본 → src/
        r = console.run(self.root, ["request", d, "--node", "blog", "--note", "워커 결과"], "cli")
        self.assertEqual(r["code"], 0, r["output"])
        first = r["output"].splitlines()[0]
        self.assertIn("received", first)
        self.assertIn("오류 0개", first)
        self.assertIn("AI 결과 도착", first)
        lst = freq.list_requests(self.root)
        self.assertEqual((lst[0]["status"], lst[0]["kind"], lst[0]["node"], lst[0]["files"]), ("received", "folder", "blog", 1))
        rid = lst[0]["id"]
        self.assertTrue(os.path.isfile(os.path.join(self.root, "inbox", rid, "out", "image", "a.meta.yaml")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "inbox", rid, "out", "a.png")))
        pv = freq.preview(self.lib(), rid)
        c0 = next(i for i in pv["items"] if i["id"] == "c0")
        self.assertEqual((c0["checked"], c0["src"]), (True, "a.png"))
        freq.apply(self.lib(), rid, [i["id"] for i in pv["items"] if i["checked"]])
        self.assertIn("dev-icon", self.lib().nodes)

    def test_am_request_src_target_and_errors(self):
        import console
        d = self._result_dir("create:\n  - { path: image/a.meta.yaml }\nupdate:\n  - node: nope\n    set_rules: {tone: x}\n",
                             {"image/a.meta.yaml": "id: dev-icon\ntype: image\ntitle: 아이콘\nfile: a.png\n"})
        r = console.run(self.root, ["request", d, "--src", self.folder, "--target", "codex"], "cli")
        self.assertEqual(r["code"], 2)  # 오류 항목이 있으면 실패로 알리되 요청은 화면에 남는다
        self.assertIn("오류 1개", r["output"].splitlines()[0])
        self.assertIn("nope", r["output"])
        req = freq._load(self.root, freq.list_requests(self.root)[0]["id"])
        self.assertEqual((req["status"], req["target"]), ("received", "codex"))
        self.assertTrue(os.path.isfile(os.path.join(self.root, "inbox", req["id"], "package", "prompt.md")))
        self.assertEqual({f["name"] for f in req["files"]}, {"a.png", "b.png", "same.png", "style.css"})
        # 만들기 전에 멈추는 경우: plan 없음, 문법 오류, 없는 노드, inbox 안 폴더 — 요청을 남기지 않는다
        n = len(freq.list_requests(self.root))
        bad = os.path.join(self.drop, "bad")
        write(bad, "x.txt", "x")
        self.assertIn("plan.yaml이 없습니다", console.run(self.root, ["request", bad], "cli")["output"])
        write(bad, "plan.yaml", "create: [\n")
        self.assertEqual(console.run(self.root, ["request", bad], "cli")["code"], 2)
        self.assertEqual(console.run(self.root, ["request", d, "--node", "none"], "cli")["code"], 2)
        inside = os.path.join(self.root, "inbox", req["id"], "out")
        self.assertIn("inbox/ 밖", console.run(self.root, ["request", inside], "cli")["output"])
        self.assertEqual(console.run(self.root, ["request"], "cli")["code"], 2)
        self.assertEqual(len(freq.list_requests(self.root)), n)

    def test_bad_plan_reported(self):
        req = self.prepared()
        out = os.path.join(self.root, "inbox", req["id"], "out")
        write(out, "plan.yaml", "request: x\ncreate: [ {path: image/none.meta.yaml} ]\nupdate:\n  - node: nope\n    set_rules: {tone: x}\n")
        pv = freq.preview(self.lib(), req["id"])
        self.assertTrue(all(i.get("error") for i in pv["items"]))
        self.assertTrue(all(not i["checked"] for i in pv["items"]))

    def test_skill_create_preview_request_list_and_apply(self):
        req = self.prepared()
        out = os.path.join(self.root, "inbox", req["id"], "out")
        write(out, "skills/example-skill/SKILL.md", "---\nname: example-skill\ndescription: Example workflow\n---\nDo the work.\n")
        write(out, "skills/example-skill/references/guide.md", "Example guide.\n")
        write(out, "plan.yaml", f"request: {req['id']}\ncreate:\n  - type: skill\n    path: skills/example-skill\n    uses: blog\n    source: external\n    commit: abc123\n    license: MIT\n")
        pv = freq.preview(self.lib(), req["id"])
        item = pv["items"][0]
        self.assertEqual((item["node_type"], item["approval"], item["uses"]), ("skill", "human", "blog"))
        self.assertTrue(item["checked"])
        self.assertEqual(freq.list_requests(self.root)[0]["proposed_skills"][0]["name"], "example-skill")
        freq.apply(self.lib(), req["id"], [item["id"]])
        lib = self.lib()
        self.assertEqual(lib.nodes["example-skill"]["type"], "skill")
        self.assertEqual(lib.nodes["example-skill"]["origin"]["commit"], "abc123")
        self.assertIn("example-skill", lib.nodes["blog"]["uses"])
        self.assertTrue(os.path.isfile(os.path.join(self.root, "skills", "example-skill", "references", "guide.md")))

    def test_coordinator_skill_approval_stays_disabled(self):
        req = self.prepared()
        out = os.path.join(self.root, "inbox", req["id"], "out")
        write(out, "skills/example-skill/SKILL.md", "---\nname: example-skill\ndescription: Example workflow\n---\nSteps.\n")
        write(out, "plan.yaml", f"request: {req['id']}\ncreate:\n  - type: skill\n    path: skills/example-skill\n    uses: blog\n    approval: coordinator\n")
        item = freq.preview(self.lib(), req["id"])["items"][0]
        self.assertFalse(item["checked"])
        self.assertIn("조율자 승인은 꺼져 있음", item["error"])
        self.assertTrue(freq.coordinator_skill_allowed("example-skill", item["draft_sha256"], {"example-skill@" + item["draft_sha256"]}))
        self.assertFalse(freq.coordinator_skill_allowed("example-skill", item["draft_sha256"], set()))
        result = freq.apply(self.lib(), req["id"], [item["id"]])
        self.assertEqual(result["applied"], [])
        self.assertNotIn("example-skill", self.lib().nodes)

    def test_skill_draft_change_after_preview_blocks_apply(self):
        req = self.prepared()
        out = os.path.join(self.root, "inbox", req["id"], "out")
        draft = os.path.join(out, "skills", "example-skill", "SKILL.md")
        write(out, "skills/example-skill/SKILL.md",
              "---\nname: example-skill\ndescription: Example workflow\n---\nUse these steps and verify.\n")
        write(out, "plan.yaml", f"request: {req['id']}\ncreate:\n  - type: skill\n    path: skills/example-skill\n    uses: blog\n")
        item = freq.preview(self.lib(), req["id"])["items"][0]
        with open(draft, "a", encoding="utf-8") as stream:
            stream.write("changed after preview\n")
        with self.assertRaisesRegex(ValueError, "미리보기 후"):
            freq.apply(self.lib(), req["id"], [item["id"]])
        self.assertNotIn("example-skill", self.lib().nodes)

    def test_skill_draft_broken_reference_blocks_preview(self):
        req = self.prepared()
        out = os.path.join(self.root, "inbox", req["id"], "out")
        write(out, "skills/example-skill/SKILL.md",
              "---\nname: example-skill\ndescription: Example workflow\n---\nRead [guide](references/missing.md).\n")
        write(out, "plan.yaml", f"request: {req['id']}\ncreate:\n  - type: skill\n    path: skills/example-skill\n    uses: blog\n")
        item = freq.preview(self.lib(), req["id"])["items"][0]
        self.assertFalse(item["checked"])
        self.assertIn("깨진 상대 참조", item["error"])


if __name__ == "__main__":
    unittest.main()
