import test from "node:test";
import assert from "node:assert/strict";
import ris from "../research-citations.js";

test("research citations retain Arabic and do not create records from metadata", () => {
  const row = { title: "تقرير\nER  -", url: "https://example.org/a", date: "2026-01-02" };
  assert.equal(ris([row, row, { ...row, url: "javascript:void(0)" }]),
    "TY  - ELEC\r\nTI  - تقرير ER -\r\nDA  - 2026/01/02\r\nUR  - https://example.org/a\r\nER  -\r\n");
  assert.equal(ris([]), "");
});
