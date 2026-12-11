# DIPT public website

A static Next.js site: no server and no database. Every page is generated at
build time from the JSON files in `data/`, which the research machine writes.

```
website/
  data/           papers.json, excluded.json, stats.json, categories.json
                  (written by python -m dipt.site_export; do not edit by hand)
  pages/          the pages: papers, a paper, topics, scores, selection, about
  components/     layout, result rows, the feedback form, the share panel
  lib/papers.js   build-time data access and display labels
  public/         rss.xml, __forms.html (Netlify form definition), _headers
  out/            the built site, created by npm run build (not committed)
```

## Build

Needs Node.js 20.9 or later (22 is what the research machine uses).

```
npm ci
npm run build      # writes out/
```

To look at the result locally:

```
python -m http.server 8090 --directory out
```

The feedback form cannot submit locally; it needs Netlify, and says so.

## Deploy

The research machine builds and uploads the site to Netlify after every
scheduled cycle (`python -m dipt.site_publish`). See `docs/DEPLOYMENT.md` in
the project root.

## Things that are easy to break

- **The feedback form is declared twice**: in `components/FeedbackForm.js`
  and in `public/__forms.html`. Netlify only registers fields it finds in the
  static file, so a field added to one must be added to the other.
- **The font variable lives on `:root`** (`pages/_app.js`). Moving it onto a
  wrapper element makes every page fall back to Times New Roman, because
  `--ox-font-sans` is defined on `:root` in terms of it.
- **List pages pass slim records** (`toListItem` in `lib/papers.js`). Passing
  whole paper records embeds every summary in every list page.
- **Design tokens**: colours, sizes and radii come from the `--ox-*` custom
  properties at the top of `styles/globals.css`. Do not hard-code them.
