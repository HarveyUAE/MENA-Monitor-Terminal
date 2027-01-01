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

test('of two equally relevant dates, Coming up takes the one on the Gulf first', () => {
  const at = (date, title, theatre, relevance = 'medium') => ({ date, title, theatre, relevance });
  assert.deepEqual(pure.curateUpcoming([at('2026-12-31', 'UNDOF mandate up for renewal', 'lebanon'), at('2027-01-01', 'EU cut-off of Russian LNG', 'gulf'), at('2027-01-03', 'New US Congress convenes', 'iran', 'high')]).map(e => e.date),
    ['2027-01-03', '2027-01-01', '2026-12-31']);
});

test('reasonText says how a level was set in plain words and leaves unknown notes alone', () => {
  assert.equal(pure.reasonText(['held at 5: criterion last met 2026-12-26, hold until 2026-12-31']), 'Stays at 5 until at least 31 Dec. The last event this serious was on 26 Dec.');
  assert.equal(pure.reasonText(['highest of its countries: SA, KW', 'criterion 4 met']), "Set by its highest countries: Saudi Arabia and Kuwait. This week's reports meet level 4.");
  assert.equal(pure.reasonText(['criterion 4 met', 'second reading: 5 not confirmed']), "This week's reports meet level 4. A second reading of the reports did not support level 5.");
  assert.equal(pure.reasonText(['A new note']), 'A new note');
});
