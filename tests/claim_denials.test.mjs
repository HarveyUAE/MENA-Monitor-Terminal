import test from "node:test";
import assert from "node:assert/strict";
import clusters from "../wire-clusters.js";

test("competing reports stay grouped but cannot supply each other's summaries",()=>{
  for(const [left,right] of [
    ["Saudi Arabia intercepts two Houthi drones","Saudi Arabia failed to intercept two Houthi drones"],
    ["Saudi Arabia intercepts two Houthi drones","Two Houthi drones were not intercepted by Saudi Arabia"],
    ["Drone strike kills three in Baghdad","No casualties after drone strike in Baghdad"],
    ["Iran closes Strait of Hormuz","Iran denies closing Strait of Hormuz"],
    ["Iraq halts oil exports via Turkey","Iraq denies halting oil exports via Turkey"],
    ["Iran attacks US base in Qatar","Iran denies attacking US base in Qatar"],
    ["Iran closes Strait of Hormuz","Iran cannot confirm closure of Strait of Hormuz"],
    ["Drone strike kills three in Baghdad","Officials unable to verify deaths in Baghdad drone strike"],
    ["Iran attacks US base in Qatar","Iran attack on US base in Qatar could not be independently verified"],
  ]){
    for(const [lead,other] of [[left,right],[right,left]]){
      assert.equal(clusters.reportConflict(lead,other),false);
      assert.equal(clusters.summaryMatches(lead,other),false,other);
      assert.equal(clusters.summaryMatches(lead,lead,other),false,other);
    }
  }
});

test("a denial about casualties does not deny the strike",()=>{
  const lead="Iran attacks US base in Qatar";
  assert.ok(clusters.summaryMatches(lead,"Iran attacks US base in Qatar, no casualties reported"));
  assert.ok(clusters.summaryMatches(lead,"Iran denies casualties after attacking US base in Qatar"));
  assert.ok(clusters.summaryMatches("Drone strike causes no casualties","No casualties reported after drone strike"));
});

test("the reader rejects both directions of each competing report pair",()=>{
  for(const [claim,challenge] of [
    ["Death toll rises to three in airstrike on Iraq’s Jurf Al-Sakhr","Iraq finds no evidence of Jurf al-Sakhar airstrike"],
    ["Airstrike in Jurf al-Sakhr","Iraqi Intelligence Document Rules Out Airstrike on Two Vehicles in Jurf Al-Sakhar"],
    ["Airstrike on Iraq's Ain al-Asad air base","Iraq rules out airstrike at Ayn Al Asad airbase"],
    ["Airstrike on Al Udeid airbase","Qatar finds no evidence of Al-Udeid airbase airstrike"],
    ["Airstrike on Al Udeid airbase","Qatar rules out airstrike on Al Udeid airbase"],
    ["Iran closes Strait of Hormuz","Iran denies closing the Strait of Hormuz"],
    ["Iraq halts oil exports via Turkey","Iraq denies halting oil exports via Turkey"],
    ["Saudi Arabia intercepts two Houthi drones","Saudi Arabia failed to intercept 2 Houthi drones"],
    ["UKMTO #267: Tanker hit by mine","UKMTO #267: Tanker hit by a missile, not a mine"],
  ]){
    for(const [lead,other] of [[claim,challenge],[challenge,claim]]){
      assert.ok(clusters.summaryMatches(lead,lead,lead),lead);
      for(const [excerpt,title] of [[other,other],[lead,other],[other,lead]]){
        assert.equal(clusters.summaryMatches(lead,excerpt,title),false,lead);
      }
    }
  }
});

test("a denial can still use a matching report and an unrelated negative does not veto it",()=>{
  for(const [lead,excerpt] of [
    ["Airstrike on Al Udeid airbase","Officials rule out casualties after the airstrike on Al Udeid airbase."],
    ["Qatar rules out airstrike on Al Udeid airbase","Investigators found no evidence of an airstrike at Al Udeid."],
    ["UKMTO #267: Tanker hit by a missile, not a mine","The tanker was struck by a missile, not a naval mine."],
    ["UKMTO #267: Tanker hit by mine","The vessel was struck by a naval mine, not a missile."],
  ])assert.ok(clusters.summaryMatches(lead,excerpt),lead);
});
