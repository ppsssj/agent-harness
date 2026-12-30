import type { JsxPropValueKind } from "./protocol";
import type { PropsProjection, PropsProjectionEntry } from "./jsxPropsProjection";

/** PROVISIONAL design values (owner review of the real screen pending): rows shown in the graph label, and the longest row text in characters. */
export const DEFAULT_PROPS_LABEL_LIMIT = 3;
export const PROPS_LABEL_ROW_CHARS = 24;

export interface PropsLabelRow {
  name: string;
  /** What the graph draws: name=value, cut at PROPS_LABEL_ROW_CHARS characters with an ellipsis. */
  text: string;
  /** The same row uncut (the Inspector and tooltips use it). */
  fullText: string;
  truncated: boolean;
  /** How many other distinct values the prop has at other sites (0 when there is one). */
  variants: number;
}

export interface PropsLabel {
  siteCount: number;
  rows: PropsLabelRow[];
  moreCount: number;
  moreText: string | null;
  /** A spread of unknown content: the rows are not the whole set that reaches the component. */
  unknownSpread: boolean;
  hasChildren: boolean;
}

const byCodeUnits = (a: string, b: string): number => (a < b ? -1 : a > b ? 1 : 0);

function cut(text: string, max: number): { text: string; truncated: boolean } {
  const chars = Array.from(text);
  if (chars.length <= max) {
    return { text, truncated: false };
  }
  return { text: chars.slice(0, max - 1).join("") + "…", truncated: true };
}

function rowOf(entry: PropsProjectionEntry): PropsLabelRow {
  const first = entry.values[0];
  const fullText = `${entry.name}=${first ? first.display : "(value text not recorded)"}`;
  const shown = cut(fullText, PROPS_LABEL_ROW_CHARS);
  return { name: entry.name, text: shown.text, fullText, truncated: shown.truncated, variants: Math.max(entry.values.length - 1, 0) };
}

/** The few rows the graph label shows for the props of one component relation, and how many were left out. Pure; the projection is not changed. */
export function propsLabelFrom(projection: PropsProjection, limit: number = DEFAULT_PROPS_LABEL_LIMIT): PropsLabel {
  const max = Number.isInteger(limit) && limit >= 0 ? limit : DEFAULT_PROPS_LABEL_LIMIT;
  const received = projection.props.filter((p) => p.delivered !== "no");
  const ordered = [...received].sort((a, b) => b.passedAtSites - a.passedAtSites || byCodeUnits(a.name, b.name));
  const rows = ordered.slice(0, max).map(rowOf);
  const moreCount = Math.max(ordered.length - rows.length, 0);
  return {
    siteCount: projection.siteCount,
    rows,
    moreCount,
    moreText: moreCount > 0 ? `+${moreCount} more` : null,
    unknownSpread: !projection.complete,
    hasChildren: projection.childrenSites > 0,
  };
}
