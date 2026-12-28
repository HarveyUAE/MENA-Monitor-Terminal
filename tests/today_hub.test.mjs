import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const { pure } = require('../today-hub.js');

test('possessive handles plural nouns ending in s without doubling apostrophe-s', () => {
  assert.equal(pure.possessive("Iran's Revolutionary Guards"), "Iran's Revolutionary Guards'");
  assert.equal(pure.possessive('Hamas'), "Hamas'");
  assert.equal(pure.possessive('UAE'), "UAE's");
  assert.equal(pure.possessive("Iran's"), "Iran's");
  assert.equal(pure.possessive(''), '');
});

test('curateUpcoming deduplicates recurring series to next occurrence and prioritizes high relevance', () => {
  const curated = pure.curateUpcoming([
    { date: '2026-12-23', title: 'U.S. weekly petroleum inventories', relevance: 'medium' },
    { date: '2026-12-30', title: 'U.S. weekly petroleum inventories', relevance: 'medium' },
    { date: '2026-12-31', title: 'UNIFIL mandate expires under Resolution 2790', relevance: 'high' },
    { date: '2027-01-05', title: 'Saudi Aramco crude prices for February', relevance: 'high' },
  ]);
  assert.equal(curated.length, 3);
  assert.deepEqual(
    curated.map(e => [e.date, e.title]),
    [
      ['2026-12-31', 'UNIFIL mandate expires under Resolution 2790'],
      ['2027-01-05', 'Saudi Aramco crude prices for February'],
      ['2026-12-23', 'U.S. weekly petroleum inventories'],
    ]
  );
});

test('reasonText says how a level was set in plain words and leaves unknown notes alone', () => {
  assert.equal(pure.reasonText(['held at 5: criterion last met 2026-12-26, hold until 2026-12-31']), 'Held at 5: last met on 26 Dec. It can fall after 31 Dec if nothing as serious happens.');
  assert.equal(pure.reasonText(['highest of its countries: SA, KW', 'criterion 4 met']), "Set by its highest country: Saudi Arabia, Kuwait. This week's reports meet level 4.");
  assert.equal(pure.reasonText(['A new note']), 'A new note');
});
