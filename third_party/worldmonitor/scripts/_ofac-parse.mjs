// Extracted from World Monitor, scripts/seed-sanctions-pressure.mjs, commit b473c1aa5ecf196251d5b4bdd90e2ad8a0fecec8.
// Copyright (C) 2024-2026 Elie Habib. Licensed under AGPL-3.0-only; see ../LICENSE.
// Changed for MENA Monitor on 25 December 2026: only the OFAC parser and its helpers are kept,
// the parser is exported, and the three programme codes that contain spaces are accepted.
import sax from 'sax';
import { aircraftRegistrationCountry } from './shared/aircraft-registration-country.mjs';
import { countryNameToIso2, COUNTRY_NAME_TO_ISO2, normalizeCountryToken } from './shared/country-name-to-iso2.cjs';
import { ofacRegistrationToIdentifier } from './_sema-sanctions.mjs';

const REGION_NAMES = new Intl.DisplayNames(['en'], { type: 'region' });
const PROGRAM_CODE_RE = /^(?:[A-Z0-9][A-Z0-9-]{1,24}|CAATSA - [A-Z]+|SOUTH SUDAN)$/;

// MENA Monitor, 25 December 2026: a ship's radio number (MMSI) is kept too.
function registrationIdentifier(typeName, number) {
  const digits = String(number || '').trim();
  return /^MMSI$/i.test(String(typeName).trim()) && /^\d{9}$/.test(digits) ? `mmsi:${digits}` : ofacRegistrationToIdentifier(typeName, number);
}

function local(name) {
  const colon = name.indexOf(':');
  return colon === -1 ? name : name.slice(colon + 1);
}

function uniqueSorted(values) {
  return [...new Set(values.filter(Boolean).map((v) => String(v).trim()).filter(Boolean))].sort((a, b) => a.localeCompare(b));
}

function compactNote(value) {
  const note = String(value || '').replace(/\s+/g, ' ').trim();
  if (!note) return '';
  return note.length > 240 ? `${note.slice(0, 237)}...` : note;
}

function hasCountryCode(code) {
  return Boolean(code) && code !== 'XX';
}

function ofacDateEpoch(y, m, d) {
  if (!y) return 0;
  const month = Math.max(1, m);
  const day = Math.max(1, d);
  const ms = Date.UTC(y, month - 1, day);
  const date = new Date(ms);
  return date.getUTCFullYear() === y && date.getUTCMonth() === month - 1 && date.getUTCDate() === day ? ms : 0;
}

function parseOfacResponse(response, source, t0) {
  return new Promise((resolve, reject) => {
    // strict=true: case-sensitive tag names. xmlns=false: we strip prefixes manually.
    const parser = sax.parser(true, { trim: false, normalize: false });

    // ── Reference maps (built first, small, kept for cross-reference) ──────────
    const areaCodes   = new Map(); // ID → { code, name }
    const countriesByName = new Map();
    const countryNamesByCode = new Map();
    const featureTypes = new Map(); // ID → label string
    const relationTypes = new Map();
    const parentLinks = new Map(); // child profile ID -> direct parent profile IDs
    const entryProfiles = [];
    const legalBasis  = new Map(); // ID → shortRef string
    const idRegDocTypes = new Map(); // ID → label string
    const idRegDocsByIdentity = new Map(); // identityId → { typeId, number }[]
    const locations   = new Map(); // ID → { codes[], names[] }
    const parties     = new Map(); // profileId → { name, entityType, countryCodes[], countryNames[] }
    const entries     = [];
    let datasetDate   = 0;
    let bytesReceived = 0;

    // ── Element stack & text buffer ────────────────────────────────────────────
    const stack = []; // local element names
    let text = '';    // accumulated character data for current leaf

    // ── Section flags ──────────────────────────────────────────────────────────
    let inDateOfIssue       = false;
    let inAreaCodeValues    = false;
    let inCountryValues     = false;
    let inFeatureTypeValues = false;
    let inRelationTypeValues = false;
    let inLegalBasisValues  = false;
    let inIDRegDocTypeValues = false;
    let inIDRegDocuments    = false;
    let inLocations         = false;
    let inDistinctParties   = false;
    let inSanctionsEntries  = false;

    // ── Current-object accumulators ────────────────────────────────────────────
    // DateOfIssue
    let doiYear = 0, doiMonth = 1, doiDay = 1;

    // AreaCode / FeatureType / LegalBasis (reference value section)
    let refId = '', refShortRef = '', refDescription = '';
    let countryIso2 = '';

    // Location
    let locId = '';
    let locAreaCodeIds = null; // string[] | null

    // DistinctParty / Profile
    let partyFixedRef = '';
    let profileId = '', profileSubTypeId = '', identityId = '';
    let curDoc = null;           // { typeId, identityId, number }
    let aliases = null;          // Alias[]
    let curAlias = null;         // { primary, typeId, names[] }, Primary Latin name first
    let namePartsBuf = null;     // string[] collecting NamePartValue text
    let docNamePrimaryLatin = false;
    let profileFeatures = null;  // Feature[]
    let curFeature = null;       // { featureTypeId, locationIds[], detail, details[] }

    // SanctionsEntry
    let entryId = '', entryProfileId = '';
    let entryDates = null;       // number[] (epochs from EntryEvent.Date)
    let entryMeasureDates = null; // number[] (from SanctionsMeasure.DatePeriod)
    let entryPrograms = null;    // string[]
    let entryNoteComments = null; // string[] (non-program comments)
    let entryLegalIds = null;    // string[] (LegalBasisID from EntryEvent)

    // Date sub-elements (shared by multiple contexts)
    let dateYear = 0, dateMonth = 1, dateDay = 1;
    let dateHasMonth = false, dateHasDay = false;
    let inEntryEventDate = false;
    let inMeasureDatePeriod = false;
    let inFeatureDatePeriod = false;
    let featDateBounds = null;
    let featDateInvalid = false;

    // ── Helpers ────────────────────────────────────────────────────────────────
    const epoch = ofacDateEpoch;

    function resolveLocation(_locId) {
      const ids = locAreaCodeIds;
      const mapped = ids.map((id) => areaCodes.get(id)).filter(Boolean);
      const pairs = [...new Map(mapped.map((item) => [item.code, item.name])).entries()]
        .filter(([code]) => code.length > 0)
        .sort(([a], [b]) => a.localeCompare(b));
      return { codes: pairs.map(([c]) => c), names: pairs.map(([, n]) => n) };
    }

    function countryName(code) {
      return countryNamesByCode.get(code) ?? REGION_NAMES.of(code) ?? code;
    }

    // OFAC writes flags as names. Its own country list misses some flag states
    // (Cook Islands, Gabon) and spellings (Antigua & Barbuda); the shared map covers them.
    function flagCountry(flag) {
      if (/\bfalse\b/i.test(flag)) return null;
      // Exact aliases such as Congo (Kinshasa) are valid. Never strip an unknown
      // qualifier such as Former or Disputed to turn it into a current registry.
      if (/[()]/.test(flag)) {
        const officialName = /^(Iran \(Islamic Republic of\)|Bolivia \(Plurinational State of\)|Venezuela \(Bolivarian Republic of\)|Tanzania \(United Republic of\)|Micronesia \(Federated States of\)|Moldova \(Republic of\)|Netherlands \(Kingdom of the\)|Taiwan \(Province of China\))$/i;
        return COUNTRY_NAME_TO_ISO2[normalizeCountryToken(flag)]
          ?? (officialName.test(flag.trim()) ? countryNameToIso2(flag) : null);
      }
      const code = countriesByName.get(flag.toLowerCase()) ?? countryNameToIso2(flag);
      return hasCountryCode(code) ? code : null;
    }

    const REGISTRIES = {
      SANCTIONS_ENTITY_TYPE_VESSEL: { feature: 'Vessel Flag', country: flagCountry },
      SANCTIONS_ENTITY_TYPE_AIRCRAFT: { feature: 'Aircraft Tail Number', country: aircraftRegistrationCountry },
    };

    function registryCountry(entityType) {
      const registry = REGISTRIES[entityType];
      if (!registry) return null;
      const codes = (profileFeatures ?? [])
        .filter(feat => featureTypes.get(feat.featureTypeId) === registry.feature)
        .flatMap(feat => feat.details)
        .map(registry.country);
      const [code] = codes;
      return code && codes.every(other => other === code) ? code : null;
    }

    function finalizeParty() {
      const primaryAlias = aliases?.find((a) => a.primary)
        || aliases?.find((a) => a.typeId === '1403')
        || aliases?.[0];
      const name = primaryAlias?.names[0] || 'Unnamed designation';

      let entityType = 'SANCTIONS_ENTITY_TYPE_ENTITY';
      if (profileSubTypeId === '1') entityType = 'SANCTIONS_ENTITY_TYPE_VESSEL';
      else if (profileSubTypeId === '2') entityType = 'SANCTIONS_ENTITY_TYPE_AIRCRAFT';
      else if (profileFeatures?.some((f) => /birth|citizenship|nationality/i.test(featureTypes.get(f.featureTypeId) || ''))) {
        entityType = 'SANCTIONS_ENTITY_TYPE_INDIVIDUAL';
      }

      const seen = new Map();
      for (const feat of profileFeatures ?? []) {
        if (!/location/i.test(featureTypes.get(feat.featureTypeId) || '')) continue;
        for (const lid of feat.locationIds) {
          const loc = locations.get(lid);
          if (!loc) continue;
          loc.codes.forEach((code, i) => { if (hasCountryCode(code) && !seen.has(code)) seen.set(code, loc.names[i] ?? ''); });
        }
      }
      // A vessel's flag or an aircraft's state of registry names a registry, often
      // of convenience, so it never joins countryCodes, which feed risk scores and
      // country briefs as sanctions pressure.
      const registryCode = registryCountry(entityType);
      const flag = registryCode ? { code: registryCode, name: countryName(registryCode) } : null;
      const sorted = [...seen.entries()].sort(([a], [b]) => a.localeCompare(b));

      // The primary name's other scripts lead so the bounded screening index keeps them.
      const aliasNames = [...new Set([
        ...uniqueSorted(primaryAlias?.names.slice(1) ?? []),
        ...uniqueSorted((aliases ?? []).flatMap((a) => a.names)),
      ])].filter((part) => part !== name);
      const identifiers = uniqueSorted([
        ...(idRegDocsByIdentity.get(identityId) || []).map((doc) => (
          registrationIdentifier(idRegDocTypes.get(doc.typeId) || '', doc.number)
        )),
        ...(profileFeatures ?? []).map((feat) => (
          registrationIdentifier(featureTypes.get(feat.featureTypeId) || '', feat.detail)
        )),
      ]);
      const dobs = uniqueSorted((profileFeatures ?? []).flatMap((feat) => feat.dobs || []));
      parties.set(profileId, {
        name,
        entityType,
        countryCodes: sorted.map(([c]) => c),
        countryNames: sorted.map(([, n]) => n),
        flag,
        aircraftHasCurrentTail: entityType === 'SANCTIONS_ENTITY_TYPE_AIRCRAFT' && (profileFeatures ?? []).some(feat =>
          featureTypes.get(feat.featureTypeId) === 'Aircraft Tail Number' && feat.details.some(detail => detail.trim())),
        aliases: aliasNames,
        identifiers,
        dobs,
      });
    }

    function finalizeEntry() {
      const party = parties.get(entryProfileId);
      const name = party?.name || 'Unnamed designation';
      const programs = uniqueSorted((entryPrograms ?? []).filter((c) => PROGRAM_CODE_RE.test(c)));
      const allDates = [...(entryDates ?? []), ...(entryMeasureDates ?? [])];
      const effectiveAt = String(allDates.length > 0 ? Math.max(...allDates) : 0);

      const commentNote = (entryNoteComments ?? []).find((c) => c);
      const legalNote = (entryLegalIds ?? []).map((id) => legalBasis.get(id) || '').find((n) => n) || '';
      const note = compactNote(commentNote || legalNote);

      entries.push({
        id: `${source.label}:${entryId || entryProfileId}`,
        name,
        entityType: party?.entityType || 'SANCTIONS_ENTITY_TYPE_ENTITY',
        countryCodes: party?.countryCodes ?? [],
        countryNames: party?.countryNames ?? [],
        programs: programs.length > 0 ? programs : [source.label],
        sourceLists: [source.label],
        effectiveAt,
        isNew: false,
        note,
        ...(party?.flag ? { _flagCode: party.flag.code, _flagName: party.flag.name } : {}),
        ...(party?.entityType === 'SANCTIONS_ENTITY_TYPE_AIRCRAFT' ? { _aircraftHasCurrentTail: party.aircraftHasCurrentTail } : {}),
        _aliases: party?.aliases ?? [],
        _identifiers: party?.identifiers ?? [],
        ...(party?.dobs?.length ? { _dobs: party.dobs } : {}),
      });
      entryProfiles.push(entryProfileId);
    }

    // ── SAX event handlers ─────────────────────────────────────────────────────
    parser.onopentag = (node) => {
      const name = local(node.name);
      const attrs = node.attributes;
      stack.push(name);
      text = '';

      switch (name) {
        // ── Section markers ──
        case 'DateOfIssue':       inDateOfIssue = true; break;
        case 'AreaCodeValues':    inAreaCodeValues = true; break;
        case 'CountryValues':     inCountryValues = true; break;
        case 'FeatureTypeValues': inFeatureTypeValues = true; break;
        case 'RelationTypeValues': inRelationTypeValues = true; break;
        case 'LegalBasisValues':  inLegalBasisValues = true; break;
        case 'IDRegDocTypeValues': inIDRegDocTypeValues = true; break;
        case 'IDRegDocuments':    inIDRegDocuments = true; break;
        case 'Locations':         inLocations = true; break;
        case 'DistinctParties':   inDistinctParties = true; break;
        case 'SanctionsEntries':  inSanctionsEntries = true; break;

        // ── Reference values ──
        case 'AreaCode':
          if (inAreaCodeValues) { refId = attrs.ID || ''; refDescription = attrs.Description || ''; }
          break;
        case 'Country':
          if (inCountryValues) countryIso2 = attrs.ISO2 || '';
          break;
        case 'FeatureType':
          if (inFeatureTypeValues) refId = attrs.ID || '';
          break;
        case 'RelationType':
          if (inRelationTypeValues) refId = attrs.ID || '';
          break;
        case 'ProfileRelationship': {
          if (attrs.Former !== 'false') break;
          const type = relationTypes.get(attrs.RelationTypeID);
          let child = attrs['From-ProfileID'], parent = attrs['To-ProfileID'];
          if (type === 'Owns, controls, or operates') [child, parent] = [parent, child];
          else if (!['Owned or Controlled By', 'Acting for or on behalf of', 'Property in the interest of'].includes(type)) break;
          if (child && parent && child !== parent) {
            const links = parentLinks.get(child) || new Set();
            links.add(parent);
            parentLinks.set(child, links);
          }
          break;
        }
        case 'LegalBasis':
          if (inLegalBasisValues) { refId = attrs.ID || ''; refShortRef = attrs.LegalBasisShortRef || ''; }
          break;
        case 'IDRegDocType':
          if (inIDRegDocTypeValues) { refId = attrs.ID || ''; refDescription = attrs.IDRegDocTypeName || ''; }
          break;
        case 'IDRegDocument':
          if (inIDRegDocuments) {
            curDoc = { typeId: attrs.IDRegDocTypeID || '', identityId: attrs.IdentityID || '', number: '' };
          }
          break;

        // ── Locations ──
        case 'Location':
          if (inLocations) { locId = attrs.ID || ''; locAreaCodeIds = []; }
          break;
        case 'LocationAreaCode':
          if (locAreaCodeIds && attrs.AreaCodeID) locAreaCodeIds.push(attrs.AreaCodeID);
          break;

        // ── DistinctParty / Profile ──
        case 'DistinctParty':
          if (inDistinctParties) { partyFixedRef = attrs.FixedRef || ''; aliases = []; profileFeatures = []; }
          break;
        case 'Profile':
          if (inDistinctParties) { profileId = attrs.ID || partyFixedRef; profileSubTypeId = attrs.PartySubTypeID || ''; identityId = ''; }
          break;
        case 'Identity':
          if (inDistinctParties) identityId = attrs.ID || '';
          break;
        case 'Alias':
          if (inDistinctParties) curAlias = { primary: attrs.Primary === 'true', typeId: attrs.AliasTypeID || '', names: [] };
          break;
        case 'DocumentedName':
          // An alias holds one DocumentedName per script; DocNameStatusID 1 is "Primary Latin".
          if (curAlias) { namePartsBuf = []; docNamePrimaryLatin = attrs.DocNameStatusID === '1'; }
          break;
        case 'Feature':
          if (inDistinctParties) curFeature = { featureTypeId: attrs.FeatureTypeID || '', locationIds: [], detail: '', details: [], dobs: [] };
          break;
        case 'VersionLocation':
          if (curFeature && attrs.LocationID) curFeature.locationIds.push(attrs.LocationID);
          break;

        // ── SanctionsEntry ──
        case 'SanctionsEntry':
          if (inSanctionsEntries) {
            entryId = attrs.ID || ''; entryProfileId = attrs.ProfileID || '';
            entryDates = []; entryMeasureDates = []; entryPrograms = []; entryNoteComments = []; entryLegalIds = [];
          }
          break;
        case 'EntryEvent':
          if (entryDates) inEntryEventDate = true;
          break;
        case 'SanctionsMeasure':
          if (entryDates) inMeasureDatePeriod = false; // reset, set when we see DatePeriod
          break;
        case 'DatePeriod':
          if (entryMeasureDates) inMeasureDatePeriod = true;
          else if (curFeature) { inFeatureDatePeriod = true; featDateBounds = new Set(); featDateInvalid = false; }
          break;
        case 'Date':
        case 'From':
        case 'To':
          dateYear = 0; dateMonth = 1; dateDay = 1; dateHasMonth = false; dateHasDay = false;
          break;
      }
    };

    parser.onclosetag = (rawName) => {
      const name = local(rawName);
      const t = text.trim();
      text = '';
      stack.pop();

      switch (name) {
        // ── DateOfIssue ──
        case 'DateOfIssue': inDateOfIssue = false; datasetDate = epoch(doiYear, doiMonth, doiDay); break;

        // ── Shared Year/Month/Day (context determined by flags) ──
        case 'Year':
          if (inDateOfIssue) doiYear = Number(t) || 0;
          else dateYear = Number(t) || 0;
          break;
        case 'Month':
          if (inDateOfIssue) doiMonth = Number(t) || 1;
          else { dateMonth = Number(t) || 1; dateHasMonth = Boolean(Number(t)); }
          break;
        case 'Day':
          if (inDateOfIssue) doiDay = Number(t) || 1;
          else { dateDay = Number(t) || 1; dateHasDay = Boolean(Number(t)); }
          break;

        // ── Section close ──
        case 'AreaCodeValues':    inAreaCodeValues = false; break;
        case 'CountryValues':     inCountryValues = false; break;
        case 'FeatureTypeValues': inFeatureTypeValues = false; break;
        case 'RelationTypeValues': inRelationTypeValues = false; break;
        case 'LegalBasisValues':  inLegalBasisValues = false; break;
        case 'IDRegDocTypeValues': inIDRegDocTypeValues = false; break;
        case 'IDRegDocuments':    inIDRegDocuments = false; break;
        case 'Locations':         inLocations = false; break;
        case 'DistinctParties':   inDistinctParties = false; break;
        case 'SanctionsEntries':  inSanctionsEntries = false; break;

        // ── Reference values ──
        case 'AreaCode':
          if (inAreaCodeValues && refId) areaCodes.set(refId, { code: t, name: refDescription });
          break;
        case 'Country':
          if (inCountryValues && t && /^[A-Z]{2}$/.test(countryIso2) && hasCountryCode(countryIso2)) {
            countriesByName.set(t.toLowerCase(), countryIso2);
            countryNamesByCode.set(countryIso2, t);
          }
          break;
        case 'FeatureType':
          if (inFeatureTypeValues && refId) featureTypes.set(refId, t);
          break;
        case 'RelationType':
          if (inRelationTypeValues && refId) relationTypes.set(refId, t);
          break;
        case 'LegalBasis':
          if (inLegalBasisValues && refId) legalBasis.set(refId, refShortRef || t);
          break;
        case 'IDRegDocTypeName':
          if (inIDRegDocTypeValues) refDescription = t || refDescription;
          break;
        case 'IDRegDocType':
          if (inIDRegDocTypeValues && refId) idRegDocTypes.set(refId, refDescription || t);
          break;
        case 'IDRegistrationNo':
          if (curDoc) curDoc.number = t;
          break;
        case 'IDRegDocument':
          if (curDoc?.identityId) {
            const list = idRegDocsByIdentity.get(curDoc.identityId) || [];
            list.push(curDoc);
            idRegDocsByIdentity.set(curDoc.identityId, list);
          }
          curDoc = null;
          break;
        case 'VersionDetail':
          if (curFeature && t) {
            curFeature.detail = t;
            curFeature.details.push(t);
          }
          break;

        // ── Locations ──
        case 'Location':
          if (locAreaCodeIds !== null) {
            locations.set(locId, resolveLocation(locId));
            locId = ''; locAreaCodeIds = null;
          }
          break;

        // ── DistinctParty / Profile ──
        case 'NamePartValue':
          if (namePartsBuf !== null && t) namePartsBuf.push(t);
          break;
        case 'DocumentedName':
          if (curAlias && namePartsBuf?.length) curAlias.names[docNamePrimaryLatin ? 'unshift' : 'push'](namePartsBuf.join(' '));
          namePartsBuf = null;
          break;
        case 'Alias':
          if (curAlias) { aliases.push(curAlias); curAlias = null; }
          break;
        case 'Feature':
          if (curFeature) { profileFeatures.push(curFeature); curFeature = null; }
          break;
        case 'Profile':
          if (inDistinctParties && profileId) finalizeParty();
          profileId = ''; profileSubTypeId = ''; identityId = ''; aliases = []; profileFeatures = [];
          break;
        case 'DistinctParty':
          partyFixedRef = '';
          break;

        // ── SanctionsEntry date contexts ──
        case 'Date':
          if (inEntryEventDate && entryDates) {
            const e = epoch(dateYear, dateMonth, dateDay);
            if (e > 0) entryDates.push(e);
          }
          break;
        case 'From':
          if (inMeasureDatePeriod && entryMeasureDates) {
            const e = epoch(dateYear, dateMonth, dateDay);
            if (e > 0) entryMeasureDates.push(e);
          } else if (inFeatureDatePeriod) {
            if (dateYear >= 1850 && dateHasMonth && dateHasDay) {
              const d = new Date(Date.UTC(dateYear, dateMonth - 1, dateDay));
              if (d.getUTCFullYear() === dateYear && d.getUTCMonth() === dateMonth - 1 && d.getUTCDate() === dateDay) {
                featDateBounds.add(`${String(dateYear).padStart(4, '0')}-${String(dateMonth).padStart(2, '0')}-${String(dateDay).padStart(2, '0')}`);
              } else {
                featDateInvalid = true;
              }
            } else {
              featDateInvalid = true;
            }
          }
          break;
        case 'To':
          if (inFeatureDatePeriod) {
            if (dateYear >= 1850 && dateHasMonth && dateHasDay) {
              const d = new Date(Date.UTC(dateYear, dateMonth - 1, dateDay));
              if (d.getUTCFullYear() === dateYear && d.getUTCMonth() === dateMonth - 1 && d.getUTCDate() === dateDay) {
                featDateBounds.add(`${String(dateYear).padStart(4, '0')}-${String(dateMonth).padStart(2, '0')}-${String(dateDay).padStart(2, '0')}`);
              } else {
                featDateInvalid = true;
              }
            } else {
              featDateInvalid = true;
            }
          }
          break;
        case 'EntryEvent':
          inEntryEventDate = false;
          break;
        case 'SanctionsMeasure':
          inMeasureDatePeriod = false;
          break;
        case 'DatePeriod':
          if (inFeatureDatePeriod && curFeature && !featDateInvalid && featDateBounds?.size === 1
            && /^birthdate$/i.test(featureTypes.get(curFeature.featureTypeId) || '')) {
            curFeature.dobs.push([...featDateBounds][0]);
          }
          inMeasureDatePeriod = false;
          inFeatureDatePeriod = false;
          featDateBounds = null;
          featDateInvalid = false;
          break;

        // ── SanctionsEntry leaf data ──
        case 'LegalBasisID':
          if (entryLegalIds) entryLegalIds.push(t);
          break;
        case 'Comment':
          if (entryPrograms !== null) entryPrograms.push(t);
          if (entryNoteComments !== null && t && !PROGRAM_CODE_RE.test(t)) entryNoteComments.push(t);
          break;

        case 'SanctionsEntry':
          if (entryDates !== null) finalizeEntry();
          entryId = ''; entryProfileId = ''; entryDates = null; entryMeasureDates = null;
          entryPrograms = null; entryNoteComments = null; entryLegalIds = null;
          break;
      }
    };

    parser.ontext = (chunk) => { text += chunk; };
    parser.oncdata = (chunk) => { text += chunk; };

    parser.onerror = (err) => {
      parser.resume(); // keep streaming; log but don't abort — partial results are valid
      console.warn(`  ${source.label}: SAX parse warning: ${err.message}`);
    };

    parser.onend = () => {
      // Relationships can follow SanctionsEntries. Resolve once all direct
      // addresses are known; do not recurse through missing parents or cycles.
      entries.forEach((entry, index) => {
        const countries = new Map();
        if (entry.entityType === 'SANCTIONS_ENTITY_TYPE_ENTITY' && entry.countryCodes.length === 0) {
          for (const parentId of parentLinks.get(entryProfiles[index]) || []) {
            const parent = parties.get(parentId);
            parent?.countryCodes.forEach((code, i) => countries.set(code, parent.countryNames[i] || code));
          }
        }
        const sorted = [...countries].sort(([a], [b]) => a.localeCompare(b));
        entry.parentCountryCodes = sorted.map(([code]) => code);
        entry.parentCountryNames = sorted.map(([, name]) => name);
      });
      console.log(`  ${source.label}: ${(bytesReceived / 1024).toFixed(0)}KB streamed, ${entries.length} entries parsed (${Date.now() - t0}ms)`);
      resolve({ entries, datasetDate });
    };

    // Stream response body through the SAX parser chunk by chunk.
    // response.body is a web ReadableStream (Node.js 20 native fetch).
    const decoder = new TextDecoder('utf-8');
    (async () => {
      try {
        for await (const chunk of response.body) {
          bytesReceived += chunk.byteLength;
          parser.write(decoder.decode(chunk, { stream: true }));
        }
        // Flush any remaining bytes in the decoder
        const tail = decoder.decode();
        if (tail) parser.write(tail);
        parser.close();
      } catch (err) {
        reject(err);
      }
    })();
  });
}

export { parseOfacResponse };
