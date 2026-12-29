import type { JsxProp, JsxPropValueKind, JsxSite } from "./protocol";

/** How one passed value is shown. Only what the source text says: an identifier or expression is never evaluated or resolved. */
export function formatPropValue(kind: JsxPropValueKind, text: string | undefined): string {
  if (kind === "boolean-shorthand") {
    return "true";
  }
  if (text === undefined || text === "") {
    return "(value text not recorded)";
  }
  switch (kind) {
    case "string":
    case "number":
      return text;
    case "identifier":
    case "expression":
      return `{${text}}`;
    case "jsx":
      return text.startsWith("<") ? `{${text}}` : text;
    default:
      return text;
  }
}

export interface PropsValueSummary {
  kind: JsxPropValueKind;
  display: string;
  sites: number;
}

export interface PropsProjectionEntry {
  name: string;
  /** Use sites that pass this prop explicitly. */
  passedAtSites: number;
  delivered: JsxProp["delivered"];
  /** How the component reads it, as the analyzer reported it (the first non-null one when sites differ), or null. */
  receivedAs: string | null;
  values: PropsValueSummary[];
}

export interface PropsSpreadSummary {
  expression: string;
  /** Names listed only when the spread is an object literal; null means unknown (never guessed). */
  names: string[] | null;
  sites: number;
}

export interface PropsProjection {
  siteCount: number;
  props: PropsProjectionEntry[];
  spreads: PropsSpreadSummary[];
  childrenSites: number;
  /** False when a spread of unknown content means the explicit props are not the whole set that reaches the component. */
  complete: boolean;
}

const byCodeUnits = (a: string, b: string): number => (a < b ? -1 : a > b ? 1 : 0);

/** A deterministic, input-order independent summary of the explicit props passed at the use sites of one component relation. */
export function projectJsxProps(sites: readonly JsxSite[]): PropsProjection {
  const entries = new Map<string, { passed: number; delivered: JsxProp["delivered"]; receivedAs: string | null; values: Map<string, PropsValueSummary> }>();
  const spreads = new Map<string, PropsSpreadSummary>();
  let childrenSites = 0;
  let complete = true;
  const ordered = [...sites].sort((a, b) => byCodeUnits(a.file, b.file) || a.line - b.line || a.column - b.column);
  for (const site of ordered) {
    if (site.children) {
      childrenSites += 1;
    }
    for (const prop of site.props) {
      let entry = entries.get(prop.name);
      if (!entry) {
        entry = { passed: 0, delivered: prop.delivered, receivedAs: null, values: new Map() };
        entries.set(prop.name, entry);
      }
      entry.passed += 1;
      if (entry.receivedAs === null && prop.receivedAs !== null) {
        entry.receivedAs = prop.receivedAs;
      }
      const display = formatPropValue(prop.valueKind, prop.valueText);
      const key = `${prop.valueKind}\u0000${display}`;
      const value = entry.values.get(key);
      if (value) {
        value.sites += 1;
      } else {
        entry.values.set(key, { kind: prop.valueKind, display, sites: 1 });
      }
    }
    for (const spread of site.spreads) {
      if (spread.names === null) {
        complete = false;
      }
      const key = `${spread.expression}\u0000${spread.names === null ? "?" : spread.names.join(",")}`;
      const known = spreads.get(key);
      if (known) {
        known.sites += 1;
      } else {
        spreads.set(key, { expression: spread.expression, names: spread.names === null ? null : [...spread.names], sites: 1 });
      }
    }
  }
  return {
    siteCount: sites.length,
    props: [...entries.entries()]
      .sort((a, b) => byCodeUnits(a[0], b[0]))
      .map(([name, e]) => ({
        name,
        passedAtSites: e.passed,
        delivered: e.delivered,
        receivedAs: e.receivedAs,
        values: [...e.values.values()].sort((a, b) => b.sites - a.sites || byCodeUnits(a.display, b.display)),
      })),
    spreads: [...spreads.values()].sort((a, b) => byCodeUnits(a.expression, b.expression) || b.sites - a.sites),
    childrenSites,
    complete,
  };
}
