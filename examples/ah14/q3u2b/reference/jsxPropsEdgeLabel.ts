import { projectJsxProps } from "./jsxPropsProjection";
import { propsLabelFrom } from "./jsxPropsLabel";
import type { JsxSite } from "./protocol";

/** PROVISIONAL (owner review of the real screen pending): the texts of the label and the readability rule. */
export type PropsEdgeLabelLineKind = "sites" | "prop" | "more" | "spread";

export interface PropsEdgeLabelLine {
  kind: PropsEdgeLabelLineKind;
  text: string;
}

export interface PropsEdgeLabel {
  lines: PropsEdgeLabelLine[];
  /** The three different quantities a reader must not mix up. */
  siteCount: number;
  /** Props that exist but are not drawn (the "+N more props" line). */
  hiddenProps: number;
  /** Other distinct values of the DRAWN props, summed. */
  otherValues: number;
}

/** What a graph label may draw for one JSX relation, or null when there is nothing to say. Pure: nothing is changed, nothing is resolved. */
export function propsEdgeLabelFrom(sites: readonly JsxSite[] | null | undefined, limit?: number): PropsEdgeLabel | null {
  if (!sites || sites.length === 0) {
    return null;
  }
  const label = propsLabelFrom(projectJsxProps(sites), limit);
  if (label.rows.length === 0 && label.moreCount === 0 && !label.unknownSpread) {
    return null;
  }
  const lines: PropsEdgeLabelLine[] = [{ kind: "sites", text: label.siteCount === 1 ? "1 site" : `${label.siteCount} sites` }];
  let otherValues = 0;
  for (const row of label.rows) {
    otherValues += row.variants;
    const marker = row.variants > 0 ? ` (+${row.variants} ${row.variants === 1 ? "value" : "values"})` : "";
    lines.push({ kind: "prop", text: row.text + marker });
  }
  if (label.moreCount > 0) {
    lines.push({ kind: "more", text: `+${label.moreCount} more ${label.moreCount === 1 ? "prop" : "props"}` });
  }
  if (label.unknownSpread) {
    lines.push({ kind: "spread", text: "+ spread (unknown props)" });
  }
  return { lines, siteCount: label.siteCount, hiddenProps: label.moreCount, otherValues };
}

/** When the props label may be drawn: only at the Symbol layer, only under a policy that uses the readability rules, never while exporting, and only when the label text reaches the readable size. */
export function propsLabelVisible(input: { layer: string | null; policyOn: boolean; exporting: boolean; zoom: number; nominalPx: number; targetPx: number }): boolean {
  const { layer, policyOn, exporting, zoom, nominalPx, targetPx } = input;
  if (!policyOn || exporting || layer !== "symbol") {
    return false;
  }
  if (![zoom, nominalPx, targetPx].every((v) => Number.isFinite(v) && v > 0)) {
    return false;
  }
  return nominalPx * zoom >= targetPx;
}

/** The font size in px of a CSS font shorthand such as "600 10px Inter" or "italic 12.5px/1.2 'Foo Bar'"; the fallback when it has none or is not a positive number. */
export function nominalFontPx(font: string, fallback = 10): number {
  const m = /(?:^|\s)(\d+(?:\.\d+)?)px(?=$|[\s/])/.exec(font);
  const px = m ? Number(m[1]) : Number.NaN;
  return Number.isFinite(px) && px > 0 ? px : fallback;
}
