import test from "node:test";
import assert from "node:assert/strict";
import clusters from "../wire-clusters.js";

const {reportingOrigin} = clusters.create({});

test("wire credits include flattened agency datelines and named bylines", () => {
  for(const [summary,wire] of [
    ["Tel Aviv, Israel AP — Israeli police reported violence", "Associated Press"],
    ["BEIRUT (AP) — A statement", "Associated Press"],
    ["By The Associated Press", "Associated Press"],
    ["<b>By AFP</b> &mdash; Report", "AFP"],
    ["By Jane Smith, Reuters — A statement", "Reuters"],
    ["Dec 27 (Reuters) - Oil rose", "Reuters"],
    ["By Elwely Elwelly DUBAI, Dec 27 (Reuters) - Iran plans to spend more", "Reuters"],
    ["By Feras Dalatey, Nayera Abdallah, Eman Abouhassira and Maayan Lubell BEIRUT/JERUSALEM, Dec 27 (Reuters) - Israel carried out strikes", "Reuters"],
  ]) assert.equal(reportingOrigin({source:"Local Paper",summary}), wire, summary);
  assert.equal(reportingOrigin({source:"AP News (via Google News)"}), "Associated Press");
  assert.equal(reportingOrigin({source:"Reuters World"}), "Reuters");
  assert.equal(reportingOrigin({reportingOrigin:"AFP",summary:"Reuters — A statement"}), "AFP");
});

test("wire citations and quotes do not establish syndication", () => {
  for(const summary of ["Reuters reports a rise in prices", "Reuters-backed research", "AFP said talks ended",
    "Associated Press reporters visited Beirut", "According to Reuters — oil rose",
    "An official told Reuters — talks ended", "“Reuters reports a strike,” said the minister",
    "Another outlet (Reuters) - cited by local media", "Photo AP — Oil rig",
    "Officials told reporters (AP) — talks will resume"])
    assert.equal(reportingOrigin({source:"Local Paper",summary}), "", summary);
});
