# Cogic Q3 U4: props of each relation in the aggregated-relations Inspector, on demand

Start code: Cogic `feat/post-study-preparation` at commit `9fb4071` (merge of PR #120). Work in the `webview-ui` of that commit.

## Background
When several JSX relations are drawn as one aggregated edge (for example a collapsed file group), selecting the edge opens the "Aggregated relations" panel (`webview-ui/src/components/AggregatePanel.tsx`). It lists the original relations, each with its end points and its use sites ("use at file:line:column"). The props written at those use sites are not shown there. They are shown, with the component `JsxPropsList` (currently defined inside `webview-ui/src/components/Inspector.tsx`), in the Relations list of a selected node.

## Required behaviour
1. Keep the panel and its relation list exactly as they are.
2. For each relation of an aggregated panel (more than one member), when at least one of its use sites carries something to show (a written prop, a spread, or children), add a button labelled `Props` to that relation's list item. The button has `aria-expanded` (`false` when collapsed, `true` when expanded). Relations whose sites carry nothing get no button.
3. All relations start collapsed: by default the panel contains no props list at all and its text is the same as before apart from the new `Props` buttons.
4. Activating the button (click, and Enter or Space from the keyboard) expands that relation only: inside its own list item it shows the existing props list component (`JsxPropsList`, markup with `data-testid="jsx-props"` and one `.jsxPropsSite` block per use site, in source order). Activating it again collapses it. Expanding one relation never expands another, and the props of different relations or different use sites are never merged into one value or one list.
5. Reuse the existing component. It has to be importable from both `Inspector.tsx` and `AggregatePanel.tsx` without a circular import (move it to its own file, behaviour and markup unchanged).
6. Unchanged: the panel of a single relation (one member), the Relations list of a selected node and its props blocks, the existing graph, layout, edge routing and every other Inspector behaviour, the visual design (reuse existing button and text styles; add CSS only if needed).

## Not allowed
Changing the analyzer, `GraphPayload` or any file under `src/` (the extension side); changing the WebGL or React Flow renderers; adding dependencies; changing tests that exist; publishing or merging anything.

## Done when
`npm run lint` and `npm run lint:webview` report no errors, `npm run build:all` passes, and the behaviour above holds in the real extension (an acceptance test drives it through the Playwright Electron harness; it is not part of the task files).
