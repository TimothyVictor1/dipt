/**
 * Where the site is served from, and where feedback goes.
 *
 * Both are fixed when the site is built, from environment variables set by
 * `dipt.site_publish`, so the same code runs on Netlify (at the root, feedback
 * through Netlify Forms) and on GitHub Pages (in a sub-folder, feedback as a
 * GitHub issue).
 */

/** The sub-folder the site is served from, such as '/dipt-site', or ''. */
export const BASE_PATH = (process.env.NEXT_PUBLIC_BASE_PATH || '').replace(/\/+$/, '');

/** `owner/repo` whose issues collect feedback, or '' to use Netlify Forms. */
export const FEEDBACK_REPO = process.env.NEXT_PUBLIC_FEEDBACK_REPO || '';

/** A path on this site, for plain links that Next.js does not rewrite. */
export function sitePath(path) {
  return `${BASE_PATH}${path}`;
}
