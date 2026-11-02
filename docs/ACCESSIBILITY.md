# Accessibility

The LearnOps interface aims at WCAG 2.2 Level AA. An automated scan does not establish that. The product does not claim a conformance certificate.

What is built into the interface:

- A skip link, a landmark structure, and a heading per workspace
- Visible focus
- Labels on the course select, search, and assessment fields
- Assessment errors in an alert, and the result in a status region that receives focus
- Colour is paired with a text state, including on the atlas
- A keyboard list of activities beside the map. The map canvas is hidden from assistive technology so the list is the navigation path
- Charts have a title and a data table
- Reduced motion is honoured
- Text uses `rem` and the page reflows to one column under 980px

`frontend/a11y-fixtures/defects.html` is an intentional bad fixture for the checker. It is not linked from the product.

Manual notes are stored in Accessibility Lab and start as `not_run`. Record the result after a pass with a keyboard, a screen reader, 200% zoom, and the contrast of the ivory, navy, and sage surfaces.

Playwright and `@axe-core/playwright` are dependencies. Run them against a started app:

```powershell
cd frontend
npx playwright test
```

A green axe result still leaves the manual checklist to do.
